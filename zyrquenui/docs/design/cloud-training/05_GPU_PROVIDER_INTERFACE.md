# 05 — Cloud GPU Provider Interface & Preflight Gate

- **Document ID:** `ZYRQUEN-CT-05`
- **Status:** `DESIGN SPECIFICATION (PHASE C — NOT IMPLEMENTED)`
- **Extends:** `apps/core/training_infrastructure/gpu/provisioner.py`, `apps/core/training_infrastructure/gpu/resource_manager.py`
- **Depends On:** `01_SYSTEM_REQUIREMENTS.md`, `04_WORKER_PROTOCOL.md`

---

## 1. Fail-Closed GPU Mandate (Zero CPU Fallback)

In the existing codebase:
- `apps/core/training_infrastructure/gpu/resource_manager.py:47-48` returns `"cpu"` when `list_gpus()` is empty.
- `apps/core/training_infrastructure/gpu/provisioner.py` defines `GpuProvider` ABC with only `LocalProvider`.

Under ZYRQUEN Ω∞ Cloud Training governance:
1. **CPU fallback is strictly forbidden** for any job with `execution_target == "cloud_gpu"`.
2. If no provider can supply a healthy CUDA GPU, or CUDA preflight fails, the job **MUST** enter **`BLOCKED_GPU_UNAVAILABLE`** with exact diagnostic cause (`NO_NVIDIA_SMI`, `TORCH_NOT_INSTALLED`, `CUDA_NOT_AVAILABLE`, `PROVIDER_QUOTA_EMPTY`, `PARITY_CHECK_FAILED`).
3. Paid GPU provisioning (`provision_machine`) **MUST NOT** execute unless an unconsumed Tier-2 HMAC token covering `max_budget_usd` has been verified (`09_SECURITY_AND_AUTHORIZATION.md`).

---

## 2. `GpuProvider` Interface Contract

Extending `apps/core/training_infrastructure/gpu/provisioner.py`:

```python
@dataclass(frozen=True)
class GpuRequestSpec:
    job_id: str
    plan_sha256: str
    tier2_approval_id: str
    min_vram_mb: int            # >= 4096
    max_hourly_usd: float
    max_budget_usd: float       # Hard ceiling
    loop_timeout_s: int         # <= 3600
    worker_bootstrap_token: str # Short-lived outbound auth token
    control_plane_url: str      # HTTPS endpoint

@dataclass(frozen=True)
class ProvisionedMachine:
    machine_id: str
    provider: str               # "runpod" | "vast" | "modal" | "dedicated_cuda"
    gpu_model: str
    gpu_count: int
    vram_total_mb: int
    hourly_rate_usd: float
    region: str
    status: str                 # "PROVISIONING" | "READY" | "TERMINATED" | "UNAVAILABLE"

class GpuProvider(ABC):
    provider_name: str

    @abstractmethod
    def check_availability(self, min_vram_mb: int, max_hourly_usd: float) -> AvailabilityResult:
        """Non-mutating probe. Must fail closed if provider unreachable or no GPU fits budget."""

    @abstractmethod
    def provision(self, spec: GpuRequestSpec) -> ProvisionedMachine:
        """Provision ephemeral GPU container/VM with outbound-only worker bootstrap env."""

    @abstractmethod
    def get_status(self, machine_id: str) -> ProvisionedMachine: ...

    @abstractmethod
    def terminate(self, machine_id: str, reason: str) -> bool:
        """Idempotent teardown guaranteeing billing stops on COMPLETED/FAILED/ABORTED/TIMEOUT."""
```

---

## 3. Supported Provider Adapter Tiers

1. **`DedicatedCudaWorkerProvider`**: Connects pre-enrolled physical or private GPU hosts running `GpuWorkerDaemon` outbound-only to Control Plane (zero per-hour cloud billing, still requires Tier-2 training approval).
2. **`CloudContainerGpuProvider` (RunPod / Vast.ai / Modal Adapters)**: Spawns ephemeral CUDA container images containing pinned `torch+cuda` + ZYRQUEN runtime code + read-only dataset/baseline mount, injects short-lived `worker_bootstrap_token`, and enforces auto-termination TTL at `loop_timeout_s + 120s` (billing safety net).
3. **`LocalProvider` Remediation**: Updated so `select_device(require_gpu=True)` raises `GpuUnavailableError("BLOCKED_GPU_UNAVAILABLE")` instead of returning `"cpu"`.

---

## 4. Mandatory Worker CUDA Preflight Gate

Before a newly provisioned or assigned GPU Worker may transition a job from `LEASED` to `RUNNING`, it executes:
1. **`tools/gpu_probe.py --strict --json`**: Verifies `nvidia-smi` present, `torch` installed, `torch.cuda.is_available() == True`, `device_count >= 1`, free VRAM `>= min_vram_mb`, and GPU temperature `< thermal_limit_c`.
2. **`tools/verify_cuda_backend.py`** (without `--allow-cpu`): Verifies CUDA tensor placement, parameter mapping, forward/loss numerical parity, gradient finiteness, and optimizer delta on an isolated clone (never touching production or `best_6g.pt`).
3. **Host Resource Check**: Enforces `CPU threads <= 2`, `disk_free >= 2.0 GB`, `RAM headroom <= 3.5 GB hard cap`.

If **any** check fails:
- Worker reports `PREFLIGHT_FAILED` with structured diagnostics.
- Control Plane terminates the defective machine (if ephemeral), records audit evidence, and either tries 1 alternate healthy GPU within budget or transitions to **`BLOCKED_GPU_UNAVAILABLE`**.

---

## 5. Cost & Auto-Termination Watchdog

- Control Plane computes running cost: `accrued_usd = (elapsed_sec / 3600.0) * hourly_rate_usd`.
- At `85%` of `max_budget_usd`: emits `BUDGET_WARNING` audit log and mobile alert.
- At `100%` of `max_budget_usd` or `loop_timeout_s = 3600s`: issues immediate `STOP` (save checkpoint + release), transitions to **`BLOCKED_BUDGET_EXCEEDED`** (or `FAILED` on timeout), and calls `provider.terminate(machine_id)` with retry until provider confirms termination.
