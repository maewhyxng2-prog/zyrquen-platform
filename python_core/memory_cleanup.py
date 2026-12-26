"""
Automated Heap Memory Cleanup Hooks for Long-Running Benchmark Evaluations.
---------------------------------------------------------------------------
Provides a lightweight, thread-safe, stdlib-only cleanup hook that:
  - Runs generational garbage collection (`gc.collect()`) at stage boundaries,
    step intervals, or when process RSS exceeds configured thresholds.
  - Invokes registered custom cache/buffer cleanup callbacks safely (errors
    are captured and counted rather than interrupting benchmark execution).
  - Clears PyTorch accelerator caches (`cuda` / `mps`) *only* if `torch` is
    already imported in `sys.modules` (zero import overhead on pure-Python runs).
  - Calls Linux glibc `malloc_trim(0)` best-effort to release freed heap arenas
    back to the OS.
  - Keeps bounded telemetry history so the hook itself cannot leak memory.
  - Never fabricates metrics; unavailable OS probes return `None`.
"""

from __future__ import annotations

import collections
import contextlib
import ctypes
import gc
import os
import resource
import sys
import threading
import time
from typing import Any, Callable, Iterator, Sequence


def get_process_rss_mb() -> float:
    """Return current process RSS in MB (Linux /proc/self/status, fallback ru_maxrss)."""
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
    except (OSError, ValueError, IndexError):
        pass
    ru_maxrss = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    # Linux reports KB, macOS/BSD reports bytes
    divisor = 1024.0 * 1024.0 if sys.platform == "darwin" else 1024.0
    return round(ru_maxrss / divisor, 2)


def get_process_heap_mb() -> float | None:
    """Return Linux VmData (private data/heap segment) in MB, or None if unavailable."""
    try:
        with open("/proc/self/status", "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmData:"):
                    kb = float(line.split()[1])
                    return round(kb / 1024.0, 2)
    except (OSError, ValueError, IndexError):
        pass
    return None


def _try_malloc_trim() -> bool:
    """Attempt glibc `malloc_trim(0)` on Linux to return freed heap arenas to the OS."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        libc = ctypes.CDLL("libc.so.6")
        trim_fn = getattr(libc, "malloc_trim", None)
        if trim_fn is None:
            return False
        trim_fn.argtypes = [ctypes.c_size_t]
        trim_fn.restype = ctypes.c_int
        return bool(trim_fn(0))
    except OSError:
        return False


def _try_clear_torch_cache() -> bool:
    """Clear PyTorch CUDA/MPS allocator cache only if torch is already loaded."""
    torch_mod = sys.modules.get("torch")
    if torch_mod is None:
        return False
    cleared = False
    cuda = getattr(torch_mod, "cuda", None)
    if cuda is not None:
        try:
            if callable(getattr(cuda, "is_available", None)) and cuda.is_available():
                empty_cache = getattr(cuda, "empty_cache", None)
                if callable(empty_cache):
                    empty_cache()
                    cleared = True
        except Exception:
            pass
    mps = getattr(torch_mod, "mps", None)
    if mps is not None:
        try:
            if callable(getattr(mps, "is_available", None)) and mps.is_available():
                empty_cache = getattr(mps, "empty_cache", None)
                if callable(empty_cache):
                    empty_cache()
                    cleared = True
        except Exception:
            pass
    return cleared


def _env_float(name: str) -> float | None:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    try:
        val = float(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
        return val if val >= 1 else default
    except ValueError:
        return default


class HeapCleanupHook:
    """Thread-safe automated heap cleanup hook for long-running benchmarks."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        interval_steps: int | None = None,
        rss_threshold_mb: float | None = None,
        rss_delta_threshold_mb: float | None = None,
        enable_malloc_trim: bool = True,
        enable_torch_cache_clear: bool = True,
        max_events: int = 128,
        extra_callbacks: Sequence[Callable[[], Any]] = (),
        on_cleanup: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.enabled = bool(enabled)
        resolved_interval = (
            _env_int("ZYRQUEN_BENCH_GC_INTERVAL", 1)
            if interval_steps is None
            else max(1, int(interval_steps))
        )
        self.interval_steps = resolved_interval
        self.rss_threshold_mb = (
            _env_float("ZYRQUEN_BENCH_RSS_THRESHOLD_MB")
            if rss_threshold_mb is None
            else rss_threshold_mb
        )
        self.rss_delta_threshold_mb = (
            _env_float("ZYRQUEN_BENCH_RSS_DELTA_MB")
            if rss_delta_threshold_mb is None
            else rss_delta_threshold_mb
        )
        self.enable_malloc_trim = bool(enable_malloc_trim)
        self.enable_torch_cache_clear = bool(enable_torch_cache_clear)
        self.max_events = max(1, int(max_events))
        self._on_cleanup = on_cleanup

        self._lock = threading.Lock()
        self._callbacks: list[Callable[[], Any]] = list(extra_callbacks)
        self._events: collections.deque[dict[str, Any]] = collections.deque(
            maxlen=self.max_events
        )
        self._step_counter = 0
        self._total_cleanups = 0
        self._total_gc_collected = 0
        self._total_rss_reclaimed_mb = 0.0
        self._malloc_trim_calls = 0
        self._torch_cache_clears = 0
        self._callback_errors = 0
        self._malloc_trim_supported = sys.platform.startswith("linux")

        initial_rss = get_process_rss_mb()
        self._rss_baseline_mb = initial_rss
        self._rss_peak_mb = initial_rss
        self._rss_last_mb = initial_rss
        self._last_cleanup_rss_mb = initial_rss

    def register(self, callback: Callable[[], Any]) -> None:
        """Register a zero-arg cleanup callback (e.g. cache.clear)."""
        with self._lock:
            if callback not in self._callbacks:
                self._callbacks.append(callback)

    def unregister(self, callback: Callable[[], Any]) -> None:
        """Remove a previously registered cleanup callback if present."""
        with self._lock:
            self._callbacks = [cb for cb in self._callbacks if cb is not callback]

    def cleanup(self, reason: str = "manual", label: str = "") -> dict[str, Any]:
        """Execute cleanup immediately and record bounded memory telemetry."""
        if not self.enabled:
            return {
                "skipped": True,
                "reason": "disabled",
                "label": label,
            }

        t0 = time.perf_counter()
        rss_before = get_process_rss_mb()
        heap_before = get_process_heap_mb()

        with self._lock:
            callbacks = list(self._callbacks)

        cb_ran = 0
        cb_errors = 0
        for cb in callbacks:
            cb_ran += 1
            try:
                cb()
            except Exception:
                cb_errors += 1

        gc_collected = gc.collect()
        torch_cleared = (
            _try_clear_torch_cache() if self.enable_torch_cache_clear else False
        )
        trimmed = _try_malloc_trim() if self.enable_malloc_trim else False

        rss_after = get_process_rss_mb()
        heap_after = get_process_heap_mb()
        reclaimed = round(max(0.0, rss_before - rss_after), 2)
        duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        event: dict[str, Any] = {
            "reason": reason,
            "label": label,
            "rss_before_mb": rss_before,
            "rss_after_mb": rss_after,
            "rss_reclaimed_mb": reclaimed,
            "heap_before_mb": heap_before,
            "heap_after_mb": heap_after,
            "gc_collected": gc_collected,
            "callbacks_ran": cb_ran,
            "callback_errors": cb_errors,
            "torch_cache_cleared": torch_cleared,
            "malloc_trimmed": trimmed,
            "duration_ms": duration_ms,
        }

        with self._lock:
            self._total_cleanups += 1
            self._total_gc_collected += gc_collected
            self._total_rss_reclaimed_mb = round(
                self._total_rss_reclaimed_mb + reclaimed, 2
            )
            if trimmed:
                self._malloc_trim_calls += 1
            if torch_cleared:
                self._torch_cache_clears += 1
            self._callback_errors += cb_errors
            self._rss_peak_mb = max(self._rss_peak_mb, rss_before, rss_after)
            self._rss_last_mb = rss_after
            self._last_cleanup_rss_mb = rss_after
            self._events.append(event)
            observer = self._on_cleanup

        if observer is not None:
            try:
                observer(dict(event))
            except Exception:
                with self._lock:
                    self._callback_errors += 1

        return event

    def maybe_cleanup(self, label: str = "") -> dict[str, Any] | None:
        """Run cleanup if step interval or RSS threshold is reached."""
        if not self.enabled:
            return None

        cur_rss = get_process_rss_mb()
        reason: str | None = None
        with self._lock:
            self._step_counter += 1
            self._rss_peak_mb = max(self._rss_peak_mb, cur_rss)
            self._rss_last_mb = cur_rss
            if (
                self.rss_threshold_mb is not None
                and cur_rss >= self.rss_threshold_mb
            ):
                reason = "rss_threshold"
            elif (
                self.rss_delta_threshold_mb is not None
                and (cur_rss - self._last_cleanup_rss_mb) >= self.rss_delta_threshold_mb
            ):
                reason = "rss_delta_threshold"
            elif self._step_counter % self.interval_steps == 0:
                reason = "interval"

        if reason is None:
            return None
        return self.cleanup(reason=reason, label=label)

    @contextlib.contextmanager
    def stage(self, label: str) -> Iterator[None]:
        """Context manager that runs heap cleanup when a benchmark stage exits."""
        try:
            yield
        finally:
            self.cleanup(reason="stage_exit", label=label)

    def __enter__(self) -> HeapCleanupHook:
        if self.enabled:
            now_rss = get_process_rss_mb()
            with self._lock:
                self._rss_baseline_mb = now_rss
                self._rss_peak_mb = max(self._rss_peak_mb, now_rss)
                self._rss_last_mb = now_rss
                self._last_cleanup_rss_mb = now_rss
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.enabled:
            self.cleanup(reason="benchmark_exit", label="final")

    def summary(self, *, include_recent_events: int = 8) -> dict[str, Any]:
        """Return compact, bounded summary telemetry suitable for benchmark reports."""
        with self._lock:
            events_slice = (
                list(self._events)[-include_recent_events:]
                if include_recent_events > 0
                else []
            )
            return {
                "enabled": self.enabled,
                "interval_steps": self.interval_steps,
                "rss_threshold_mb": self.rss_threshold_mb,
                "rss_delta_threshold_mb": self.rss_delta_threshold_mb,
                "total_cleanups": self._total_cleanups,
                "total_gc_collected": self._total_gc_collected,
                "rss_baseline_mb": self._rss_baseline_mb,
                "rss_peak_mb": self._rss_peak_mb,
                "rss_final_mb": self._rss_last_mb,
                "total_rss_reclaimed_mb": self._total_rss_reclaimed_mb,
                "malloc_trim_supported": self._malloc_trim_supported,
                "malloc_trim_calls": self._malloc_trim_calls,
                "torch_cache_clears": self._torch_cache_clears,
                "callback_errors": self._callback_errors,
                "events_recorded": len(self._events),
                "max_events": self.max_events,
                "recent_events": events_slice,
            }


def benchmark_heap_guard(
    *,
    enabled: bool = True,
    interval_steps: int | None = None,
    rss_threshold_mb: float | None = None,
    rss_delta_threshold_mb: float | None = 64.0,
    extra_callbacks: Sequence[Callable[[], Any]] = (),
    on_cleanup: Callable[[dict[str, Any]], None] | None = None,
) -> HeapCleanupHook:
    """Convenience factory returning a configured `HeapCleanupHook` for benchmarks."""
    return HeapCleanupHook(
        enabled=enabled,
        interval_steps=interval_steps,
        rss_threshold_mb=rss_threshold_mb,
        rss_delta_threshold_mb=rss_delta_threshold_mb,
        extra_callbacks=extra_callbacks,
        on_cleanup=on_cleanup,
    )
