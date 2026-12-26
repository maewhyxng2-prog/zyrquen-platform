"""ZYRQUEN Autonomous Repair Miner v8 (Real Python Code Repair Mining).

Strict fail-closed engineering contracts:
- Real Python git-history bug repair extraction only (no mocks or synthetic tasks).
- Verification runs ONLY inside a hardened Docker sandbox (`--network=none`,
  `--read-only`, `--cap-drop=ALL`, `no-new-privileges`, unprivileged user).
- If Docker sandbox or required image digest is unavailable, reports `BLOCKED`
  and exports 0 verified tasks rather than simulating results.
- Durable SQLite WAL background queue with retry backoff, append-only
  checkpoints (never overwrites), structured secret-redacted logging, and
  lease-based crash recovery.
- Never pushes, merges, trains models, or alters approval gates.
"""

from .connectors import (
    fetch_github_repo_metadata,
    get_connector_status,
    redact_secrets,
    upload_manifest_to_drive,
)
from .dedup_split import (
    DEFAULT_LOCKED_HELDOUT,
    build_repair_task,
    deduplicate_tasks,
    extract_target_functions,
    split_tasks_no_leakage,
)
from .queue_store import MinerQueueStore
from .sandbox import (
    build_hardened_docker_argv,
    check_bubblewrap_sandbox,
    check_docker_sandbox,
    check_sandbox_with_fallback,
    run_pytest_in_docker_sandbox,
    validate_image_ref,
)

SCHEMA_VERSION = "zyrquen.autonomous_miner.v8"

__all__ = [
    "SCHEMA_VERSION",
    "DEFAULT_LOCKED_HELDOUT",
    "MinerQueueStore",
    "build_hardened_docker_argv",
    "build_repair_task",
    "check_bubblewrap_sandbox",
    "check_docker_sandbox",
    "check_sandbox_with_fallback",
    "deduplicate_tasks",
    "extract_target_functions",
    "fetch_github_repo_metadata",
    "get_connector_status",
    "redact_secrets",
    "run_pytest_in_docker_sandbox",
    "split_tasks_no_leakage",
    "upload_manifest_to_drive",
    "validate_image_ref",
]
