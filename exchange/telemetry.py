"""Process telemetry captured while a session is being processed.

These numbers describe the *server process* (RSS, Python heap, CPU, threads),
not the simulated market.  They appear in the session analytics report next to
the matching-engine latency and heap-operation counts.
"""

from __future__ import annotations

import time
import tracemalloc

import psutil


class ProcessTelemetry:
    """Reusable snapshot helper for the worker thread."""

    def __init__(self) -> None:
        self.process = psutil.Process()
        self.started = self.process.create_time()
        self.peak_rss_mb = 0.0
        # Prime psutil's CPU counter; the first call always returns 0.0.
        self.process.cpu_percent(None)

    def snapshot(self) -> dict:
        memory = self.process.memory_info()
        rss_mb = memory.rss / (1024 * 1024)
        peak_bytes = getattr(memory, "peak_wset", 0) or memory.rss
        peak_mb = peak_bytes / (1024 * 1024)
        self.peak_rss_mb = max(self.peak_rss_mb, rss_mb, peak_mb)

        py_current = py_peak = None
        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
            py_current = current / (1024 * 1024)
            py_peak = peak / (1024 * 1024)

        cpu = self.process.cpu_times()
        # cpu_percent(None) measures the interval since the previous call.
        cpu_percent = self.process.cpu_percent(None)

        return {
            "rss_mb": round(rss_mb, 2),
            "peak_rss_mb": round(self.peak_rss_mb, 2),
            "vms_mb": round(memory.vms / (1024 * 1024), 2),
            "cpu_percent": round(cpu_percent, 2),
            "cpu_user_s": round(cpu.user, 3),
            "cpu_system_s": round(cpu.system, 3),
            "cpu_total_s": round(cpu.user + cpu.system, 3),
            "threads": self.process.num_threads(),
            "uptime_s": round(time.time() - self.started, 1),
            "py_current_mb": (
                round(py_current, 2) if py_current is not None else None
            ),
            "py_peak_mb": round(py_peak, 2) if py_peak is not None else None,
            "tracemalloc": tracemalloc.is_tracing(),
        }
