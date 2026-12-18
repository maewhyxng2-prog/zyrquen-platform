from contextlib import ExitStack
import importlib
import os
import sqlite3
import sys
from pathlib import Path
from unittest import mock

PY_CORE = Path(__file__).resolve().parents[1]
REPO_ROOT = PY_CORE.parent
for path in (str(PY_CORE), str(REPO_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)


def _seed_workflow_run(conn: sqlite3.Connection, run_id: str = "run-1") -> None:
    cols = {
        row[1]: {"notnull": bool(row[3]), "default": row[4]}
        for row in conn.execute("PRAGMA table_info(workflow_runs)").fetchall()
    }
    if not cols:
        conn.execute(
            """
            CREATE TABLE workflow_runs (
                id TEXT PRIMARY KEY,
                group_id TEXT NOT NULL,
                status TEXT NOT NULL,
                requires_approval INTEGER NOT NULL DEFAULT 0,
                triggered_by TEXT NOT NULL DEFAULT '',
                approved_by TEXT,
                summary TEXT NOT NULL DEFAULT '',
                stages_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT '2026-01-01T00:00:00Z',
                updated_at TEXT NOT NULL DEFAULT '2026-01-01T00:00:00Z'
            )
            """
        )
        cols = {
            row[1]: {"notnull": bool(row[3]), "default": row[4]}
            for row in conn.execute("PRAGMA table_info(workflow_runs)").fetchall()
        }

    defaults = {
        "id": run_id,
        "group_id": "grp-1",
        "status": "PENDING_APPROVAL",
        "approved_by": None,
        "stages_json": "{}",
        "summary": "gate-test",
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
    }
    insert_cols = []
    insert_vals = []
    for name, meta in cols.items():
        if name in defaults:
            insert_cols.append(name)
            insert_vals.append(defaults[name])
        elif meta["notnull"] and meta["default"] is None:
            insert_cols.append(name)
            insert_vals.append("")

    placeholders = ", ".join("?" for _ in insert_cols)
    col_sql = ", ".join(insert_cols)
    conn.execute(f"INSERT OR REPLACE INTO workflow_runs ({col_sql}) VALUES ({placeholders})", insert_vals)

def _init_isolated_db(db_path: Path) -> None:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    # สร้างไฟล์ DB เปล่าก่อน เพื่อให้ init_db() สร้าง schema สมบูรณ์แล้วค่อย seed ใน _load_db_bridge
    conn = sqlite3.connect(db_path)
    conn.close()


def _load_db_bridge(db_path: Path):
    db_path = Path(db_path).resolve()
    data_dir = db_path.parent
    ckpt_dir = data_dir / "checkpoints"

    os.environ["DB_PATH"] = str(db_path)
    os.environ["SQLITE_PATH"] = str(db_path)
    os.environ["ZYRQUEN_DB_PATH"] = str(db_path)

    import db_bridge
    module = importlib.reload(db_bridge)

    targets = [module]
    pkg_mod = sys.modules.get("python_core.db_bridge")
    if pkg_mod is not None and pkg_mod not in targets:
        targets.append(pkg_mod)
    wf_mod = sys.modules.get("intelligence_workflow") or sys.modules.get("python_core.intelligence_workflow")
    if wf_mod is not None and wf_mod not in targets:
        targets.append(wf_mod)

    for mod in targets:
        for attr, val in (("DB_PATH", db_path), ("DATA_DIR", data_dir), ("CHECKPOINT_DIR", ckpt_dir)):
            if hasattr(mod, attr):
                setattr(mod, attr, val)
        if hasattr(mod, "_ensured_data_dirs") and isinstance(mod._ensured_data_dirs, set):
            mod._ensured_data_dirs.clear()
        get_db_fn = getattr(mod, "get_db", None)
        if callable(get_db_fn) and hasattr(get_db_fn, "__globals__"):
            g = get_db_fn.__globals__
            g["DB_PATH"] = db_path
            if "DATA_DIR" in g:
                g["DATA_DIR"] = data_dir
            if "CHECKPOINT_DIR" in g:
                g["CHECKPOINT_DIR"] = ckpt_dir
            if "_ensured_data_dirs" in g and isinstance(g["_ensured_data_dirs"], set):
                g["_ensured_data_dirs"].clear()

    if hasattr(module, "init_db") and callable(module.init_db):
        try:
            module.init_db()
        except TypeError:
            pass

    conn = module.get_db()
    try:
        db_file = next(
            (row["file"] for row in conn.execute("PRAGMA database_list").fetchall() if row["name"] == "main"),
            "",
        )
        assert Path(db_file).resolve() == db_path, f"DB mismatch: {db_file} != {db_path}"
        _seed_workflow_run(conn, "run-1")
        conn.commit()
    finally:
        conn.close()

    return module



def _fetch_run(db_path: Path, run_id: str = "run-1"):
    conn = sqlite3.connect(db_path)
    row = conn.execute(
        "SELECT status, approved_by FROM workflow_runs WHERE id = ?",
        (run_id,),
    ).fetchone()
    conn.close()
    return row


def test_non_admin_rejected_and_db_unchanged(tmp_path: Path):
    db_path = tmp_path / "gate_non_admin.db"
    _init_isolated_db(db_path)
    bridge = _load_db_bridge(db_path)

    for role in ("user", "viewer", "operator"):
        res = bridge.handle_action(
            "workflow_decide",
            {
                "run_id": "run-1",
                "decision": "approve",
                "admin_role": role,
                "admin_email": "audit-admin@zyrquen.local",
                "admin_id": "admin-1",
            },
        )
        assert res.get("ok") is False
        assert "admin" in str(res.get("error", "")).lower()

    assert _fetch_run(db_path) == ("PENDING_APPROVAL", None)


def test_missing_or_empty_role_rejected(tmp_path: Path):
    db_path = tmp_path / "gate_missing_role.db"
    _init_isolated_db(db_path)
    bridge = _load_db_bridge(db_path)

    for role in (None, "", "   "):
        res = bridge.handle_action(
            "workflow_decide",
            {
                "run_id": "run-1",
                "decision": "reject",
                "admin_role": role,
                "admin_email": "audit-admin@zyrquen.local",
                "admin_id": "admin-1",
            },
        )
        assert res.get("ok") is False
        assert "admin" in str(res.get("error", "")).lower()

    assert _fetch_run(db_path) == ("PENDING_APPROVAL", None)


def test_admin_reject_updates_isolated_db(tmp_path: Path):
    db_path = tmp_path / "gate_reject.db"
    _init_isolated_db(db_path)
    bridge = _load_db_bridge(db_path)

    res = bridge.handle_action(
        "workflow_decide",
        {
            "run_id": "run-1",
            "decision": "reject",
            "admin_role": "admin",
            "admin_email": "audit-admin@zyrquen.local",
            "admin_id": "admin-1",
            "decided_by": "audit-admin",
        },
    )
    assert res.get("ok") is True or res.get("status") == "REJECTED"
    status, approved_by = _fetch_run(db_path)
    assert status == "REJECTED"
    assert approved_by in ("audit-admin@zyrquen.local", "audit-admin", "admin", "admin-1", None)


def test_admin_approve_invokes_stubbed_runner(tmp_path: Path):
    db_path = tmp_path / "gate_approve.db"
    _init_isolated_db(db_path)
    bridge = _load_db_bridge(db_path)

    calls = []

    def fake_runner(*args, **kwargs):
        calls.append((args, kwargs))
        return {"ok": True, "status": "COMPLETED", "_verified_approval_context": True}

    runner_names = [
        name
        for name in ("handle_run_workflow", "run_workflow", "execute_workflow")
        if hasattr(bridge, name)
    ]

    payload = {
        "run_id": "run-1",
        "decision": "approve",
        "admin_role": "admin",
        "admin_email": "audit-admin@zyrquen.local",
        "admin_id": "admin-1",
        "decided_by": "audit-admin",
    }

    if runner_names:
        patches = [
            mock.patch.object(bridge, name, side_effect=fake_runner)
            for name in runner_names
        ]
        with ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            res = bridge.handle_action("workflow_decide", payload)
    else:
        res = bridge.handle_action("workflow_decide", payload)

    assert res.get("ok") is True or res.get("status") in ("COMPLETED", "APPROVED", "RUNNING")
    if runner_names:
        assert len(calls) >= 1
