"""Guards against calls to record_task_memory whose keyword arguments do not match its signature.

zyrquen_core.py wraps the outcome-learning write in try/except, so a wrong call fails silently.
"""
import ast
import inspect
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "python_core")]
from tool_center.task_memory import record_task_memory  # noqa: E402

SIG = inspect.signature(record_task_memory)


def _calls(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "record_task_memory":
            yield path.name, n


class TaskMemoryCallContract(unittest.TestCase):
    def test_every_call_site_binds_to_signature(self):
        checked = 0
        for p in sorted((ROOT / "python_core").rglob("*.py")):
            if "record_task_memory" not in p.read_text(encoding="utf-8", errors="replace"):
                continue
            for name, call in _calls(p):
                kwargs = {k.arg: object() for k in call.keywords if k.arg}
                try:
                    SIG.bind(object(), *[object()] * (len(call.args) - 1), **kwargs)
                except TypeError as e:
                    self.fail(f"{name}:{call.lineno}: {e}")
                checked += 1
        self.assertGreaterEqual(checked, 3)

    def test_outcome_learning_call_persists_row(self):
        conn = sqlite3.connect(":memory:")
        rid = record_task_memory(
            conn, trace_id=None, goal="autonomous_improvement", toolkit_ids=["automation"],
            capability_sequence=["automation.outcome_learning"], outcome_status="SUCCESS",
            context_keys=["verified_plan_hash:abc"], latency_ms=1.0, verified=True,
        )
        row = conn.execute("SELECT outcome_status, verified FROM task_memory_entries WHERE id=?", (rid,)).fetchone()
        self.assertEqual(tuple(row), ("SUCCESS", 1))


if __name__ == "__main__":
    unittest.main()
