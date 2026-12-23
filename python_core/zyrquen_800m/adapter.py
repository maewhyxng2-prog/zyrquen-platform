"""Fail-closed Adapter connecting ZYRQUEN 800M to the Agent Orchestrator.

Design guarantees:
- Independent of Native V2 checkpoints (never imports, converts, or mutates them).
- Read-only checkpoint inspection & SHA-256 verification (never overwrites files).
- Lazy PyTorch import so status reporting & contract validation work even without torch.
- Never fabricates neural outputs when torch, CUDA, or a verified checkpoint is absent.
- Every proposed plan/patch is validated against ToolCenterRegistry, path safety,
  and Python AST syntax before the Orchestrator may consider executing it.
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path, PurePosixPath
from typing import Any, Callable

# Canonical architecture specification matching python_core/zyrquen_800m/model.py
MODEL_ARCHITECTURE_ID = "ZYRQUEN_800M_INDEPENDENT"
DEFAULT_CONFIG_SPEC: dict[str, int | float] = {
    "vocab_size": 258,
    "d_model": 2048,
    "n_layers": 16,
    "n_heads": 16,
    "d_ff": 5400,
    "max_seq_len": 2048,
    "norm_eps": 1e-5,
}
EXPECTED_PARAMETER_COUNT = 800_401_408
PAD_ID = 256
EOS_ID = 257

_FORBIDDEN_CAP_PATTERNS = re.compile(r"(shell|bash|terminal|exec_cmd|subprocess|os_system)", re.IGNORECASE)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_safe_rel_path(raw_path: str) -> bool:
    clean = str(raw_path or "").strip()
    if not clean or "\x00" in clean or clean.startswith(("/", "\\")):
        return False
    norm = clean.replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return False
    posix = PurePosixPath(norm)
    if posix.is_absolute():
        return False
    return all(part not in ("", "..") for part in posix.parts)


def encode_utf8_bytes(text: str, *, max_bytes: int = 1536, add_eos: bool = False) -> list[int]:
    """Encode UTF-8 text into byte-level token IDs [0..255] (+ optional EOS=257)."""
    raw = str(text or "").encode("utf-8", errors="replace")[: max(1, int(max_bytes))]
    ids = list(raw)
    if add_eos:
        ids.append(EOS_ID)
    return ids


def decode_utf8_bytes(token_ids: list[int]) -> str:
    """Decode byte-level token IDs [0..255] ignoring PAD/EOS special tokens."""
    byte_vals: list[int] = []
    for tid in token_ids:
        if tid == EOS_ID:
            break
        if 0 <= int(tid) <= 255:
            byte_vals.append(int(tid))
    return bytes(byte_vals).decode("utf-8", errors="replace")


def probe_800m_runtime_status(
    checkpoint_path: str | Path | None = None,
    *,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Return an honest, fail-closed status snapshot for ZYRQUEN 800M."""
    torch_available = importlib.util.find_spec("torch") is not None
    cuda_available = False
    cuda_device_name: str | None = None
    if torch_available:
        try:
            import torch  # type: ignore[import-not-found]

            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                cuda_device_name = str(torch.cuda.get_device_name(0))
        except Exception:
            cuda_available = False

    env_ckpt = os.environ.get("ZYRQUEN_800M_CHECKPOINT", "").strip()
    raw_ckpt = str(checkpoint_path).strip() if checkpoint_path is not None else env_ckpt
    ckpt_exists = False
    ckpt_size_bytes: int | None = None
    ckpt_sha256: str | None = None
    sha_match: bool | None = None

    if raw_ckpt:
        p = Path(raw_ckpt)
        if p.is_file():
            ckpt_exists = True
            ckpt_size_bytes = int(p.stat().st_size)
            if expected_sha256:
                ckpt_sha256 = _sha256_file(p)
                sha_match = ckpt_sha256.lower() == expected_sha256.strip().lower()

    blockers: list[str] = []
    if not torch_available:
        blockers.append("TORCH_UNAVAILABLE")
    if not raw_ckpt:
        blockers.append("CHECKPOINT_NOT_CONFIGURED")
    elif not ckpt_exists:
        blockers.append("CHECKPOINT_MISSING")
    elif sha_match is False:
        blockers.append("CHECKPOINT_SHA256_MISMATCH")

    weights_ready = bool(torch_available and ckpt_exists and (sha_match is not False))

    return {
        "ok": True,
        "architecture": MODEL_ARCHITECTURE_ID,
        "parameter_count": EXPECTED_PARAMETER_COUNT,
        "config": dict(DEFAULT_CONFIG_SPEC),
        "weights_memory_estimate_gb": {
            "fp32": 3.20,
            "bf16": 1.60,
        },
        "torch_available": torch_available,
        "cuda_available": cuda_available,
        "cuda_device_name": cuda_device_name,
        "checkpoint_configured": bool(raw_ckpt),
        "checkpoint_path_label": Path(raw_ckpt).name if raw_ckpt else None,
        "checkpoint_present": ckpt_exists,
        "checkpoint_size_bytes": ckpt_size_bytes,
        "checkpoint_sha256": ckpt_sha256,
        "checkpoint_sha256_match": sha_match,
        "weights_ready": weights_ready,
        "connected_to_orchestrator": False,
        "adapter_status": "READY_FOR_LOAD" if weights_ready else "NOT_READY",
        "blockers": blockers,
        "external_models_used": False,
        "notes": (
            "Adapter implemented with fail-closed validation. "
            "Model is NOT marked connected to Orchestrator until end-to-end "
            "inference against a verified checkpoint passes unseen evaluation."
        ),
    }


def validate_plan_proposal(
    raw_text: str,
    *,
    allowed_capabilities: set[str],
    max_steps: int = 8,
) -> dict[str, Any]:
    """Parse and strictly validate a JSON DAG plan proposal from the model."""
    text = str(raw_text or "").strip()
    if not text:
        return {"ok": False, "status": "FAILED", "error_code": "EMPTY_OUTPUT", "steps": []}

    # Extract JSON object block if wrapped in markdown fences
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    candidate_json = fence_match.group(1) if fence_match else text
    try:
        parsed = json.loads(candidate_json)
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "status": "FAILED",
            "error_code": "INVALID_JSON",
            "error": str(exc),
            "steps": [],
        }

    if not isinstance(parsed, dict) or not isinstance(parsed.get("steps"), list):
        return {
            "ok": False,
            "status": "FAILED",
            "error_code": "INVALID_PLAN_SCHEMA",
            "error": "Expected JSON object with 'steps' array.",
            "steps": [],
        }

    steps_in = parsed["steps"]
    if not steps_in or len(steps_in) > max(1, int(max_steps)):
        return {
            "ok": False,
            "status": "FAILED",
            "error_code": "INVALID_STEP_COUNT",
            "error": f"Step count must be between 1 and {max_steps}.",
            "steps": [],
        }

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, step in enumerate(steps_in, start=1):
        if not isinstance(step, dict):
            return {
                "ok": False,
                "status": "FAILED",
                "error_code": "INVALID_STEP_SCHEMA",
                "error": f"Step {idx} must be an object.",
                "steps": [],
            }
        step_id = str(step.get("step_id") or f"step_{idx}").strip()
        cap_id = str(step.get("capability_id") or "").strip()
        step_input = step.get("input") if isinstance(step.get("input"), dict) else {}
        depends_on = step.get("depends_on") if isinstance(step.get("depends_on"), list) else []

        if not cap_id or _FORBIDDEN_CAP_PATTERNS.search(cap_id):
            return {
                "ok": False,
                "status": "BLOCKED",
                "error_code": "FORBIDDEN_CAPABILITY",
                "error": f"Capability '{cap_id}' is blocked by security policy.",
                "steps": [],
            }
        if cap_id not in allowed_capabilities:
            return {
                "ok": False,
                "status": "BLOCKED",
                "error_code": "UNREGISTERED_CAPABILITY",
                "error": f"Capability '{cap_id}' is not registered in ToolCenterRegistry.",
                "steps": [],
            }
        for dep in depends_on:
            dep_s = str(dep).strip()
            if dep_s and dep_s not in seen_ids:
                return {
                    "ok": False,
                    "status": "FAILED",
                    "error_code": "INVALID_DEPENDENCY",
                    "error": f"Step '{step_id}' references unknown/forward dependency '{dep_s}'.",
                    "steps": [],
                }
        if step_id in seen_ids:
            return {
                "ok": False,
                "status": "FAILED",
                "error_code": "DUPLICATE_STEP_ID",
                "error": f"Duplicate step_id '{step_id}'.",
                "steps": [],
            }
        seen_ids.add(step_id)
        validated.append(
            {
                "step_id": step_id,
                "capability_id": cap_id,
                "input": step_input,
                "depends_on": [str(d).strip() for d in depends_on if str(d).strip()],
            }
        )

    return {
        "ok": True,
        "status": "VALIDATED",
        "steps": validated,
        "summary": str(parsed.get("summary") or "")[:300],
    }


def validate_patch_proposal(
    *,
    file_path: str,
    proposed_source: str,
    max_chars: int = 64_000,
) -> dict[str, Any]:
    """Validate a proposed Python patch for path safety and AST syntax (read-only)."""
    if not _is_safe_rel_path(file_path):
        return {
            "ok": False,
            "status": "BLOCKED",
            "error_code": "UNSAFE_PATH",
            "error": "Path traversal or absolute path is forbidden.",
        }
    source = str(proposed_source or "")
    if not source.strip():
        return {
            "ok": False,
            "status": "FAILED",
            "error_code": "EMPTY_PATCH",
            "error": "Proposed source code is empty.",
        }
    if len(source) > max_chars:
        return {
            "ok": False,
            "status": "FAILED",
            "error_code": "PATCH_TOO_LARGE",
            "error": f"Proposed patch exceeds {max_chars} character limit.",
        }
    if file_path.endswith(".py"):
        try:
            ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            return {
                "ok": False,
                "status": "FAILED",
                "error_code": "SYNTAX_ERROR",
                "error": f"AST syntax error at line {exc.lineno}: {exc.msg}",
            }
    return {
        "ok": True,
        "status": "VALIDATED",
        "file_path": file_path.replace("\\", "/"),
        "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "bytes": len(source.encode("utf-8")),
    }


class Zyrquen800MAdapter:
    """Orchestrator-facing adapter for ZYRQUEN 800M with strict fail-closed behavior."""

    def __init__(
        self,
        *,
        checkpoint_path: str | Path | None = None,
        expected_sha256: str | None = None,
        generate_fn: Callable[[str, int], str] | None = None,
    ) -> None:
        self.checkpoint_path = Path(checkpoint_path) if checkpoint_path else None
        self.expected_sha256 = expected_sha256
        self._generate_fn = generate_fn
        self._model: Any = None
        self._device: str = "cpu"
        self._verified_sha256: str | None = None

    def get_status(self) -> dict[str, Any]:
        status = probe_800m_runtime_status(
            self.checkpoint_path,
            expected_sha256=self.expected_sha256,
        )
        status["model_loaded"] = self._model is not None or self._generate_fn is not None
        return status

    def load_checkpoint(self, *, device: str | None = None) -> dict[str, Any]:
        """Load a verified read-only ZYRQUEN 800M PyTorch checkpoint (never mutates file)."""
        status = probe_800m_runtime_status(
            self.checkpoint_path,
            expected_sha256=self.expected_sha256,
        )
        if not status["torch_available"]:
            return {
                "ok": False,
                "status": "NOT_READY",
                "error_code": "TORCH_UNAVAILABLE",
                "error": "PyTorch is not installed in this runtime.",
                "external_models_used": False,
            }
        if not self.checkpoint_path or not self.checkpoint_path.is_file():
            return {
                "ok": False,
                "status": "NOT_READY",
                "error_code": "CHECKPOINT_MISSING",
                "error": "ZYRQUEN 800M checkpoint file is missing.",
                "external_models_used": False,
            }
        if status.get("checkpoint_sha256_match") is False:
            return {
                "ok": False,
                "status": "BLOCKED",
                "error_code": "CHECKPOINT_SHA256_MISMATCH",
                "error": "Checkpoint SHA-256 does not match expected hash.",
                "external_models_used": False,
            }

        import torch  # type: ignore[import-not-found]
        from .model import Zyrquen800M, Zyrquen800MConfig

        target_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        actual_sha = _sha256_file(self.checkpoint_path)
        ckpt = torch.load(str(self.checkpoint_path), map_location=target_device, weights_only=True)
        cfg_dict = ckpt.get("config") if isinstance(ckpt, dict) else None
        cfg = Zyrquen800MConfig(**cfg_dict) if isinstance(cfg_dict, dict) else Zyrquen800MConfig()
        model = Zyrquen800M(cfg).to(target_device)
        state = ckpt.get("model_state_dict") if isinstance(ckpt, dict) and "model_state_dict" in ckpt else ckpt
        model.load_state_dict(state)
        model.eval()

        self._model = model
        self._device = target_device
        self._verified_sha256 = actual_sha
        return {
            "ok": True,
            "status": "LOADED",
            "device": target_device,
            "parameter_count": model.parameter_count(),
            "checkpoint_sha256": actual_sha,
            "external_models_used": False,
        }

    def _generate_raw(self, prompt: str, *, max_new_tokens: int = 256) -> dict[str, Any]:
        if self._generate_fn is not None:
            text = self._generate_fn(prompt, max_new_tokens)
            return {"ok": True, "text": str(text), "source": "injected_generator"}

        if self._model is None:
            status = self.get_status()
            code = status["blockers"][0] if status["blockers"] else "MODEL_NOT_LOADED"
            return {
                "ok": False,
                "status": "NOT_READY",
                "error_code": code,
                "error": "ZYRQUEN 800M checkpoint is not loaded in this runtime.",
                "external_models_used": False,
            }

        import torch  # type: ignore[import-not-found]

        ids = encode_utf8_bytes(prompt, max_bytes=max(64, self._model.cfg.max_seq_len - max_new_tokens))
        inp = torch.tensor([ids], dtype=torch.long, device=self._device)
        generated: list[int] = []
        with torch.no_grad():
            for _ in range(max(1, int(max_new_tokens))):
                if inp.shape[1] >= self._model.cfg.max_seq_len:
                    break
                logits = self._model(inp)
                next_id = int(torch.argmax(logits[0, -1]).item())
                if next_id == EOS_ID:
                    break
                generated.append(next_id)
                inp = torch.cat([inp, torch.tensor([[next_id]], dtype=torch.long, device=self._device)], dim=1)
        return {
            "ok": True,
            "text": decode_utf8_bytes(generated),
            "source": "zyrquen_800m",
            "checkpoint_sha256": self._verified_sha256,
        }

    def propose_plan(
        self,
        goal: str,
        *,
        allowed_capabilities: set[str],
        max_new_tokens: int = 384,
    ) -> dict[str, Any]:
        """Request a structured DAG plan from 800M and validate it strictly."""
        clean_goal = str(goal or "").strip()
        if not clean_goal:
            return {"ok": False, "status": "FAILED", "error_code": "EMPTY_GOAL", "steps": []}
        caps_preview = ", ".join(sorted(allowed_capabilities)[:25])
        prompt = (
            "PLAN_JSON\n"
            f"GOAL: {clean_goal}\n"
            f"ALLOWED_TOOLS: {caps_preview}\n"
            'FORMAT: {"summary":"...","steps":[{"step_id":"s1","capability_id":"...","input":{},"depends_on":[]}]}\n'
            "OUTPUT:\n"
        )
        gen = self._generate_raw(prompt, max_new_tokens=max_new_tokens)
        if not gen["ok"]:
            return {**gen, "steps": []}
        validation = validate_plan_proposal(gen["text"], allowed_capabilities=allowed_capabilities)
        return {
            **validation,
            "source": gen.get("source"),
            "external_models_used": False,
        }

    def propose_patch(
        self,
        *,
        goal: str,
        file_path: str,
        source: str,
        diagnostics: str = "",
        max_new_tokens: int = 512,
    ) -> dict[str, Any]:
        """Request a patch proposal from 800M and verify path safety + AST syntax."""
        if not _is_safe_rel_path(file_path):
            return {
                "ok": False,
                "status": "BLOCKED",
                "error_code": "UNSAFE_PATH",
                "error": "Path traversal or absolute path is forbidden.",
                "external_models_used": False,
            }
        prompt = (
            "PATCH_FILE\n"
            f"GOAL: {str(goal or '').strip()}\n"
            f"FILE: {file_path}\n"
            f"DIAGNOSTICS: {str(diagnostics or '').strip()[:600]}\n"
            f"SOURCE:\n{str(source or '')[:4000]}\n"
            "PROPOSED_SOURCE:\n"
        )
        gen = self._generate_raw(prompt, max_new_tokens=max_new_tokens)
        if not gen["ok"]:
            return gen
        checked = validate_patch_proposal(file_path=file_path, proposed_source=gen["text"])
        return {
            **checked,
            "proposed_source": gen["text"] if checked["ok"] else None,
            "source": gen.get("source"),
            "external_models_used": False,
        }

    def format_structured_response(self, goal: str, execution_result: dict[str, Any]) -> dict[str, Any]:
        """Produce a grounded, structured Thai/JSON summary from real execution output."""
        status = str(execution_result.get("status") or execution_result.get("delivery_verdict") or "UNKNOWN")
        steps = execution_result.get("steps") if isinstance(execution_result.get("steps"), list) else []
        verified_count = sum(1 for s in steps if isinstance(s, dict) and s.get("status") in ("SUCCESS", "VERIFIED", "COMPLETED"))
        failed_count = sum(1 for s in steps if isinstance(s, dict) and s.get("status") in ("FAILED", "BLOCKED"))
        return {
            "ok": True,
            "goal": str(goal or "")[:300],
            "status": status,
            "steps_total": len(steps),
            "steps_verified": verified_count,
            "steps_failed": failed_count,
            "external_models_used": False,
            "summary_th": (
                f"สถานะงาน: {status} · ผ่าน {verified_count}/{len(steps)} ขั้นตอน"
                + (f" · ล้มเหลว/ถูกบล็อก {failed_count} ขั้นตอน" if failed_count else "")
            ),
        }
