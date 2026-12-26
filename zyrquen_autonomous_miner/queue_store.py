"""Durable SQLite WAL background queue, retry backoff, crash recovery, and
append-only checkpointing for ZYRQUEN Autonomous Repair Miner v8.

All SQL queries are parameterized; checkpoints are append-only (never overwrite
existing checkpoint files or rows).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .connectors import redact_secrets

TERMINAL_STATUSES = frozenset({"VERIFIED", "FAILED", "BLOCKED", "UNVERIFIED", "DEAD_LETTER"})


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class MinerQueueStore:
    """Thread-safe SQLite WAL job queue with lease-based crash recovery."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._wal_ready = False
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        if not self._wal_ready:
            conn.execute("PRAGMA journal_mode=WAL;")
            self._wal_ready = True
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.executescript(
                        """
                        CREATE TABLE IF NOT EXISTS jobs (
                            job_id TEXT PRIMARY KEY,
                            repo TEXT NOT NULL,
                            commit_sha TEXT NOT NULL,
                            parent_sha TEXT NOT NULL,
                            subject TEXT NOT NULL,
                            payload_json TEXT NOT NULL,
                            status TEXT NOT NULL DEFAULT 'PENDING',
                            attempts INTEGER NOT NULL DEFAULT 0,
                            max_attempts INTEGER NOT NULL DEFAULT 3,
                            next_run_at REAL NOT NULL DEFAULT 0,
                            last_error TEXT,
                            worker_id TEXT,
                            lease_expires_at REAL,
                            result_json TEXT,
                            created_at TEXT NOT NULL,
                            updated_at TEXT NOT NULL,
                            UNIQUE(repo, commit_sha)
                        );
                        CREATE INDEX IF NOT EXISTS idx_jobs_claim
                            ON jobs(status, next_run_at);

                        CREATE TABLE IF NOT EXISTS checkpoints (
                            checkpoint_id TEXT PRIMARY KEY,
                            file_path TEXT NOT NULL UNIQUE,
                            sha256 TEXT NOT NULL,
                            verified_count INTEGER NOT NULL,
                            summary_json TEXT NOT NULL,
                            created_at TEXT NOT NULL
                        );

                        CREATE TABLE IF NOT EXISTS events (
                            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                            ts TEXT NOT NULL,
                            level TEXT NOT NULL,
                            event_type TEXT NOT NULL,
                            job_id TEXT,
                            message TEXT NOT NULL,
                            meta_json TEXT NOT NULL
                        );
                        """
                    )
            finally:
                conn.close()

    def log_event(
        self,
        event_type: str,
        message: str,
        *,
        level: str = "INFO",
        job_id: Optional[str] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> None:
        safe_msg = redact_secrets(message)
        safe_meta = redact_secrets(json.dumps(meta or {}, ensure_ascii=False))
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        "INSERT INTO events (ts, level, event_type, job_id, message, meta_json) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (utc_now(), level, event_type, job_id, safe_msg, safe_meta),
                    )
            finally:
                conn.close()

    def enqueue_jobs(
        self,
        candidates: Sequence[Dict[str, Any]],
        *,
        repo_name: str,
        max_attempts: int = 3,
    ) -> Dict[str, int]:
        inserted = 0
        skipped_dup = 0
        now_iso = utc_now()
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    for cand in candidates:
                        sha = str(cand["commit_sha"])
                        parent = str(cand["parent_sha"])
                        subject = redact_secrets(str(cand.get("subject", "")))
                        job_id = hashlib.sha256(f"{repo_name}:{sha}".encode("utf-8")).hexdigest()[:24]
                        cur = conn.execute(
                            "INSERT OR IGNORE INTO jobs "
                            "(job_id, repo, commit_sha, parent_sha, subject, payload_json, "
                            " status, attempts, max_attempts, next_run_at, created_at, updated_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, 'PENDING', 0, ?, 0, ?, ?)",
                            (
                                job_id,
                                repo_name,
                                sha,
                                parent,
                                subject,
                                json.dumps(cand, ensure_ascii=False),
                                max(1, int(max_attempts)),
                                now_iso,
                                now_iso,
                            ),
                        )
                        if cur.rowcount == 1:
                            inserted += 1
                        else:
                            skipped_dup += 1
            finally:
                conn.close()
        self.log_event(
            "enqueue",
            f"Enqueued {inserted} jobs (skipped {skipped_dup} duplicates)",
            meta={"repo": repo_name, "inserted": inserted, "skipped_dup": skipped_dup},
        )
        return {"inserted": inserted, "skipped_dup": skipped_dup}

    def recover_stale_jobs(self, *, now_ts: Optional[float] = None) -> Dict[str, int]:
        """Reclaim crashed/expired RUNNING jobs back to PENDING or DEAD_LETTER."""
        now = time.time() if now_ts is None else now_ts
        now_iso = utc_now()
        requeued = 0
        dead_lettered = 0
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    rows = conn.execute(
                        "SELECT job_id, attempts, max_attempts FROM jobs "
                        "WHERE status = 'RUNNING' AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
                        (now,),
                    ).fetchall()
                    for row in rows:
                        if int(row["attempts"]) >= int(row["max_attempts"]):
                            conn.execute(
                                "UPDATE jobs SET status = 'DEAD_LETTER', worker_id = NULL, "
                                "lease_expires_at = NULL, last_error = 'lease_expired_max_attempts', "
                                "updated_at = ? WHERE job_id = ?",
                                (now_iso, row["job_id"]),
                            )
                            dead_lettered += 1
                        else:
                            conn.execute(
                                "UPDATE jobs SET status = 'PENDING', worker_id = NULL, "
                                "lease_expires_at = NULL, next_run_at = ?, "
                                "last_error = 'recovered_from_expired_lease', updated_at = ? "
                                "WHERE job_id = ?",
                                (now, now_iso, row["job_id"]),
                            )
                            requeued += 1
            finally:
                conn.close()
        if requeued or dead_lettered:
            self.log_event(
                "crash_recovery",
                f"Recovered {requeued} stale jobs, dead-lettered {dead_lettered}",
                level="WARN",
                meta={"requeued": requeued, "dead_lettered": dead_lettered},
            )
        return {"requeued": requeued, "dead_lettered": dead_lettered}

    def claim_next(
        self,
        worker_id: str,
        *,
        lease_seconds: float = 300.0,
        now_ts: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        now = time.time() if now_ts is None else now_ts
        now_iso = utc_now()
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    row = conn.execute(
                        "SELECT * FROM jobs "
                        "WHERE status = 'PENDING' AND next_run_at <= ? "
                        "ORDER BY created_at ASC, job_id ASC LIMIT 1",
                        (now,),
                    ).fetchone()
                    if row is None:
                        return None
                    new_attempts = int(row["attempts"]) + 1
                    conn.execute(
                        "UPDATE jobs SET status = 'RUNNING', attempts = ?, worker_id = ?, "
                        "lease_expires_at = ?, updated_at = ? WHERE job_id = ?",
                        (new_attempts, worker_id, now + lease_seconds, now_iso, row["job_id"]),
                    )
                    item = dict(row)
                    item["attempts"] = new_attempts
                    item["status"] = "RUNNING"
                    item["payload"] = json.loads(item["payload_json"])
                    return item
            finally:
                conn.close()

    def retry_or_fail(
        self,
        job_id: str,
        error: str,
        *,
        transient: bool = True,
        backoff_base_sec: float = 2.0,
        now_ts: Optional[float] = None,
    ) -> str:
        now = time.time() if now_ts is None else now_ts
        now_iso = utc_now()
        safe_err = redact_secrets(error)[:1000]
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    row = conn.execute(
                        "SELECT attempts, max_attempts FROM jobs WHERE job_id = ?",
                        (job_id,),
                    ).fetchone()
                    if row is None:
                        return "MISSING"
                    attempts = int(row["attempts"])
                    max_attempts = int(row["max_attempts"])
                    if transient and attempts < max_attempts:
                        delay = min(300.0, backoff_base_sec * (2 ** max(0, attempts - 1)))
                        conn.execute(
                            "UPDATE jobs SET status = 'PENDING', worker_id = NULL, "
                            "lease_expires_at = NULL, next_run_at = ?, last_error = ?, updated_at = ? "
                            "WHERE job_id = ?",
                            (now + delay, safe_err, now_iso, job_id),
                        )
                        new_status = "PENDING"
                    else:
                        new_status = "DEAD_LETTER" if transient else "FAILED"
                        conn.execute(
                            "UPDATE jobs SET status = ?, worker_id = NULL, "
                            "lease_expires_at = NULL, last_error = ?, updated_at = ? WHERE job_id = ?",
                            (new_status, safe_err, now_iso, job_id),
                        )
            finally:
                conn.close()
        self.log_event(
            "retry" if new_status == "PENDING" else "job_failed",
            f"Job {job_id} -> {new_status}: {safe_err[:120]}",
            level="WARN",
            job_id=job_id,
            meta={"status": new_status, "transient": transient},
        )
        return new_status

    def complete_job(self, job_id: str, status: str, result: Dict[str, Any]) -> None:
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"Invalid terminal status: {status}")
        now_iso = utc_now()
        safe_result = json.dumps(result, ensure_ascii=False)
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        "UPDATE jobs SET status = ?, worker_id = NULL, lease_expires_at = NULL, "
                        "result_json = ?, last_error = ?, updated_at = ? WHERE job_id = ?",
                        (status, safe_result, result.get("reason"), now_iso, job_id),
                    )
            finally:
                conn.close()
        self.log_event(
            "job_complete",
            f"Job {job_id} -> {status} ({result.get('reason', '')})",
            job_id=job_id,
            meta={"status": status},
        )

    def get_counts(self) -> Dict[str, int]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute("SELECT status, COUNT(*) AS cnt FROM jobs GROUP BY status").fetchall()
                return {str(r["status"]): int(r["cnt"]) for r in rows}
            finally:
                conn.close()

    def list_results(self, statuses: Optional[Sequence[str]] = None) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                if statuses:
                    placeholders = ",".join("?" for _ in statuses)
                    rows = conn.execute(
                        f"SELECT result_json FROM jobs WHERE status IN ({placeholders}) "
                        "AND result_json IS NOT NULL ORDER BY created_at ASC, job_id ASC",
                        tuple(statuses),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT result_json FROM jobs WHERE result_json IS NOT NULL "
                        "ORDER BY created_at ASC, job_id ASC"
                    ).fetchall()
                out: List[Dict[str, Any]] = []
                for r in rows:
                    try:
                        out.append(json.loads(r["result_json"]))
                    except json.JSONDecodeError:
                        continue
                return out
            finally:
                conn.close()

    def write_checkpoint(self, checkpoint_dir: Path, summary: Dict[str, Any]) -> Dict[str, Any]:
        """Write an append-only immutable checkpoint snapshot (NEVER overwrites)."""
        checkpoint_dir = Path(checkpoint_dir)
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        payload_bytes = (json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        digest = sha256_bytes(payload_bytes)
        ts_slug = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        checkpoint_id = f"ckpt_{ts_slug}_{digest[:12]}"
        ckpt_path = checkpoint_dir / f"{checkpoint_id}.json"
        if ckpt_path.exists():
            # Append unique suffix so an existing checkpoint file is NEVER overwritten.
            checkpoint_id = f"{checkpoint_id}_{uuid.uuid4().hex[:6]}"
            ckpt_path = checkpoint_dir / f"{checkpoint_id}.json"
        sha_path = ckpt_path.with_suffix(".json.sha256")
        if ckpt_path.exists() or sha_path.exists():
            raise FileExistsError(f"Refusing to overwrite existing checkpoint: {ckpt_path}")

        ckpt_path.write_bytes(payload_bytes)
        sha_path.write_text(f"{digest}  {ckpt_path.name}\n", encoding="utf-8")

        verified_count = int(summary.get("counts", {}).get("VERIFIED", 0))
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        "INSERT INTO checkpoints "
                        "(checkpoint_id, file_path, sha256, verified_count, summary_json, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (
                            checkpoint_id,
                            str(ckpt_path),
                            digest,
                            verified_count,
                            json.dumps(summary, ensure_ascii=False),
                            utc_now(),
                        ),
                    )
            finally:
                conn.close()
        self.log_event(
            "checkpoint",
            f"Wrote immutable checkpoint {checkpoint_id}",
            meta={"checkpoint_id": checkpoint_id, "sha256": digest, "verified_count": verified_count},
        )
        return {
            "checkpoint_id": checkpoint_id,
            "file_path": str(ckpt_path),
            "sha256_file": str(sha_path),
            "sha256": digest,
        }

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(
                    "SELECT checkpoint_id, file_path, sha256, verified_count, created_at "
                    "FROM checkpoints ORDER BY created_at DESC"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()
