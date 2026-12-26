#!/usr/bin/env python3
"""
Persistent multi-lane NDJSON IPC worker for ZYRQUEN Python Core & SQLite Bridge.

Performance & reliability design:
- Isolates protocol stdout ONCE at startup (`sys.stdout = sys.stderr`) so concurrent
  worker threads never race on global `contextlib.redirect_stdout`.
- Routes requests across 3 dedicated lanes so slow compute jobs never block fast
  auth/health/read requests:
    * read    : read-only db_bridge queries & lightweight core health/list calls
    * write   : mutating db_bridge actions (serialized to eliminate SQLITE_BUSY)
    * compute : zyrquen_core compute/tool/pipeline commands
- Guards NDJSON response framing with a dedicated lock and drains all executors
  gracefully on stdin EOF.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import threading
import time
from typing import Any, Dict

from db_bridge import handle_action
from zyrquen_core import dispatch_command, init_db

READ_DB_ACTIONS = frozenset({
    "auth_status",
    "auth_find_by_email",
    "auth_find_by_id",
    "auth_list_identities",
    "auth_is_token_revoked",
    "home_summary",
    "conv_list",
    "conv_get",
    "conv_summary",
    "knowledge_list",
    "workflows_list",
    "workflow_get_run",
    "workflow_audit_logs",
    "reasoning_traces_list",
    "dev_overview",
    "dev_artifact_download",
    "admin_audit_logs",
    "admin_overview",
    "admin_overview_summary",
    "admin_export_audit_logs",
    "tools_overview",
})

READ_CORE_CMDS = frozenset({
    "init",
    "health",
    "evaluations_list",
    "_worker_stats",
})


def _clamped_env_int(name: str, default: int, lo: int, hi: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return max(lo, min(hi, int(raw)))
    except ValueError:
        return default


def classify_lane(script: str, payload_obj: Dict[str, Any]) -> str:
    if script == "db_bridge.py":
        action = str(payload_obj.get("action", ""))
        return "read" if action in READ_DB_ACTIONS else "write"
    if script == "zyrquen_core.py":
        cmd = str(payload_obj.get("cmd", ""))
        return "read" if cmd in READ_CORE_CMDS else "compute"
    return "read"


def main() -> None:
    # Redirect sys.stdout -> sys.stderr ONCE before launching worker threads
    # so print() from any thread cannot corrupt NDJSON framing on protocol_out.
    protocol_out = sys.stdout
    sys.stdout = sys.stderr

    init_db()

    read_workers = _clamped_env_int("ZYRQUEN_WORKER_READ_THREADS", 4, 1, 16)
    compute_workers = _clamped_env_int("ZYRQUEN_WORKER_COMPUTE_THREADS", 2, 1, 4)

    write_lock = threading.Lock()
    stats_lock = threading.Lock()
    stats: Dict[str, Any] = {
        "in_flight": 0,
        "completed": 0,
        "errors": 0,
        "total_latency_ms": 0.0,
        "by_lane": {"read": 0, "write": 0, "compute": 0},
        "lane_sizes": {"read": read_workers, "write": 1, "compute": compute_workers},
    }

    def send_frame(obj: Dict[str, Any]) -> None:
        encoded = json.dumps(obj, ensure_ascii=False) + "\n"
        with write_lock:
            protocol_out.write(encoded)
            protocol_out.flush()

    def execute_request(req_id: Any, script: str, payload_obj: Dict[str, Any], lane: str) -> None:
        started = time.perf_counter()
        ok = True
        result: Any = None
        err_msg = ""
        try:
            if script == "db_bridge.py":
                result = handle_action(
                    str(payload_obj.get("action", "")),
                    payload_obj.get("payload", {}) or {},
                )
            elif script == "zyrquen_core.py":
                cmd = str(payload_obj.get("cmd", ""))
                if cmd == "_worker_stats":
                    with stats_lock:
                        avg = (
                            round(stats["total_latency_ms"] / stats["completed"], 2)
                            if stats["completed"] > 0
                            else 0.0
                        )
                        result = {
                            "ok": True,
                            "in_flight": stats["in_flight"],
                            "completed": stats["completed"],
                            "errors": stats["errors"],
                            "avg_latency_ms": avg,
                            "by_lane": dict(stats["by_lane"]),
                            "lane_sizes": dict(stats["lane_sizes"]),
                        }
                else:
                    result = dispatch_command(cmd, payload_obj.get("payload", {}) or {})
            else:
                raise ValueError(f"Unsupported worker target: {script}")
        except Exception as exc:
            ok = False
            err_msg = str(exc)
        finally:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            with stats_lock:
                stats["in_flight"] = max(0, stats["in_flight"] - 1)
                stats["completed"] += 1
                if not ok:
                    stats["errors"] += 1
                stats["total_latency_ms"] += elapsed_ms
                if lane in stats["by_lane"]:
                    stats["by_lane"][lane] += 1

        if ok:
            send_frame({"id": req_id, "ok": True, "result": result})
        else:
            send_frame({"id": req_id, "ok": False, "error": err_msg})

    read_pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=read_workers, thread_name_prefix="zyrq-read"
    )
    write_pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=1, thread_name_prefix="zyrq-write"
    )
    compute_pool = concurrent.futures.ThreadPoolExecutor(
        max_workers=compute_workers, thread_name_prefix="zyrq-compute"
    )
    pools = {"read": read_pool, "write": write_pool, "compute": compute_pool}

    send_frame({"ready": True, "lanes": stats["lane_sizes"]})

    try:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except Exception as exc:
                send_frame({"id": None, "ok": False, "error": f"Invalid JSON frame: {exc}"})
                continue

            req_id = req.get("id")
            script = str(req.get("script") or "")
            payload_obj = req.get("input") or {}
            lane = classify_lane(script, payload_obj)
            pool = pools[lane]
            with stats_lock:
                stats["in_flight"] += 1
            try:
                pool.submit(execute_request, req_id, script, payload_obj, lane)
            except Exception as exc:
                with stats_lock:
                    stats["in_flight"] = max(0, stats["in_flight"] - 1)
                    stats["errors"] += 1
                send_frame({"id": req_id, "ok": False, "error": str(exc)})
    finally:
        # Drain pending work gracefully before exit so writes never truncate.
        read_pool.shutdown(wait=True)
        write_pool.shutdown(wait=True)
        compute_pool.shutdown(wait=True)


if __name__ == "__main__":
    main()
