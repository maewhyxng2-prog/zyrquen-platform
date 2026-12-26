"""Unit and integration tests for automated benchmark heap memory cleanup hooks."""

from __future__ import annotations

import gc
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from memory_cleanup import (  # noqa: E402
    HeapCleanupHook,
    benchmark_heap_guard,
    get_process_rss_mb,
)


class TestHeapCleanupHook(unittest.TestCase):
    def test_gc_collect_reclaims_cyclic_garbage(self) -> None:
        class _Node:
            def __init__(self) -> None:
                self.ref = None

        gc.collect()
        nodes = [_Node() for _ in range(200)]
        for i, n in enumerate(nodes):
            n.ref = nodes[(i + 1) % len(nodes)]
        del nodes, n

        hook = HeapCleanupHook(interval_steps=1, enable_malloc_trim=False)
        ev = hook.cleanup(reason="manual", label="cycle_test")
        self.assertGreaterEqual(ev["gc_collected"], 200)
        summary = hook.summary()
        self.assertEqual(summary["total_cleanups"], 1)
        self.assertGreaterEqual(summary["total_gc_collected"], 200)

    def test_interval_gating_and_rss_threshold(self) -> None:
        hook = HeapCleanupHook(
            interval_steps=3,
            rss_delta_threshold_mb=50.0,
            enable_malloc_trim=False,
        )
        with mock.patch("memory_cleanup.get_process_rss_mb", return_value=100.0):
            self.assertIsNone(hook.maybe_cleanup("s1"))
            self.assertIsNone(hook.maybe_cleanup("s2"))
            ev3 = hook.maybe_cleanup("s3")
            self.assertIsNotNone(ev3)
            assert ev3 is not None
            self.assertEqual(ev3["reason"], "interval")

        # Spike above rss_delta_threshold_mb triggers immediately before interval
        with mock.patch("memory_cleanup.get_process_rss_mb", return_value=165.0):
            ev_spike = hook.maybe_cleanup("s4")
            self.assertIsNotNone(ev_spike)
            assert ev_spike is not None
            self.assertEqual(ev_spike["reason"], "rss_delta_threshold")

    def test_callbacks_unregister_and_error_isolation(self) -> None:
        calls: list[str] = []

        def good_cb() -> None:
            calls.append("ok")

        def bad_cb() -> None:
            raise RuntimeError("boom")

        hook = HeapCleanupHook(enable_malloc_trim=False)
        hook.register(good_cb)
        hook.register(bad_cb)
        ev = hook.cleanup(label="cb_test")
        self.assertEqual(calls, ["ok"])
        self.assertEqual(ev["callbacks_ran"], 2)
        self.assertEqual(ev["callback_errors"], 1)

        hook.unregister(good_cb)
        hook.unregister(bad_cb)
        ev2 = hook.cleanup(label="cb_removed")
        self.assertEqual(calls, ["ok"])
        self.assertEqual(ev2["callbacks_ran"], 0)
        self.assertEqual(hook.summary()["callback_errors"], 1)

    def test_stage_context_manager_cleans_up_on_exception(self) -> None:
        hook = benchmark_heap_guard()
        with self.assertRaises(ValueError):
            with hook.stage("failing_stage"):
                raise ValueError("simulated benchmark failure")
        summary = hook.summary()
        self.assertEqual(summary["total_cleanups"], 1)
        self.assertEqual(summary["recent_events"][-1]["reason"], "stage_exit")
        self.assertEqual(summary["recent_events"][-1]["label"], "failing_stage")

    def test_bounded_event_history(self) -> None:
        hook = HeapCleanupHook(max_events=4, enable_malloc_trim=False)
        for i in range(10):
            hook.cleanup(label=f"step_{i}")
        summary = hook.summary(include_recent_events=10)
        self.assertEqual(summary["total_cleanups"], 10)
        self.assertEqual(summary["events_recorded"], 4)
        self.assertEqual(len(summary["recent_events"]), 4)
        self.assertEqual(summary["recent_events"][-1]["label"], "step_9")

    def test_torch_cache_clear_only_when_loaded(self) -> None:
        cleared_flag = {"called": False}
        fake_cuda = types.SimpleNamespace(
            is_available=lambda: True,
            empty_cache=lambda: cleared_flag.__setitem__("called", True),
        )
        fake_torch = types.SimpleNamespace(cuda=fake_cuda)

        hook = HeapCleanupHook(enable_malloc_trim=False, enable_torch_cache_clear=True)
        with mock.patch.dict(sys.modules, {"torch": fake_torch}):
            ev = hook.cleanup(label="fake_torch")
        self.assertTrue(cleared_flag["called"])
        self.assertTrue(ev["torch_cache_cleared"])
        self.assertEqual(hook.summary()["torch_cache_clears"], 1)

    def test_p1_1_benchmark_preserves_digest_and_reports_cleanup(self) -> None:
        import importlib.util

        if importlib.util.find_spec("apps.core.intelligence") is None:
            self.skipTest("apps.core.intelligence is not present in this workspace")

        runner_path = REPO_ROOT / "tests" / "benchmark" / "p1_1_runner.py"
        spec = importlib.util.spec_from_file_location("zyrq_p1_1_runner_test", runner_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["zyrq_p1_1_runner_test"] = mod
        spec.loader.exec_module(mod)

        rep_a = mod.run_p1_1_benchmark()
        rep_b = mod.run_p1_1_benchmark()
        self.assertEqual(rep_a["baseline_digest_sha256"], rep_b["baseline_digest_sha256"])
        self.assertIn("heap_cleanup", rep_a)
        self.assertGreaterEqual(rep_a["heap_cleanup"]["total_cleanups"], 8)
        self.assertGreater(get_process_rss_mb(), 0.0)

    def test_r7_benchmark_preserves_evidence_sha_and_reports_cleanup(self) -> None:
        import r7_competitive_eval as r7

        res = r7.evaluate_r7_competitive_benchmark()
        self.assertTrue(res["ok"])
        self.assertIn("heap_cleanup", res)
        self.assertEqual(res["heap_cleanup"]["total_cleanups"], 6)  # 5 agents + final exit
        self.assertEqual(res["heap_cleanup"]["callback_errors"], 0)
        self.assertTrue(res["evidence_sha256"])

    def test_benchmark_suite_reports_heap_cleanup_deterministically(self) -> None:
        from tests.benchmark_suite import run_capability_benchmark

        r1 = run_capability_benchmark()
        self.assertIn("heap_cleanup", r1)
        self.assertGreaterEqual(r1["heap_cleanup"]["total_cleanups"], 2)
        self.assertEqual(r1["heap_cleanup"]["callback_errors"], 0)


if __name__ == "__main__":
    unittest.main()
