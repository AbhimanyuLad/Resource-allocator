"""Live process and matching telemetry for the dashboard."""

from __future__ import annotations

import time
import tracemalloc
from dataclasses import dataclass

import psutil


@dataclass
class Metrics:
    """Cumulative matching statistics for the active run."""

    orders: int = 0
    trades: int = 0
    volume: int = 0
    match_ms_total: float = 0.0
    match_ms_max: float = 0.0
    heap_pushes: int = 0
    heap_pops: int = 0
    iterations: int = 0

    def reset(self) -> None:
        self.orders = 0
        self.trades = 0
        self.volume = 0
        self.match_ms_total = 0.0
        self.match_ms_max = 0.0
        self.heap_pushes = 0
        self.heap_pops = 0
        self.iterations = 0

    def record(self, result) -> None:
        self.orders += 1
        self.trades += len(result.fills)
        self.volume += sum(fill.quantity for fill in result.fills)
        self.match_ms_total += result.stats.elapsed_ms
        self.match_ms_max = max(self.match_ms_max, result.stats.elapsed_ms)
        self.heap_pushes += result.stats.pushes
        self.heap_pops += result.stats.pops
        self.iterations += result.stats.iterations

    def to_dict(self) -> dict:
        average = self.match_ms_total / self.orders if self.orders else 0.0
        return {
            "orders": self.orders,
            "trades": self.trades,
            "volume": self.volume,
            "match_ms_avg": round(average, 4),
            "match_ms_max": round(self.match_ms_max, 4),
            "heap_pushes": self.heap_pushes,
            "heap_pops": self.heap_pops,
            "heap_ops": self.heap_pushes + self.heap_pops,
            "iterations": self.iterations,
        }


class ProcessTelemetry:
    """Snapshot of the Python process doing the matching."""

    def __init__(self) -> None:
        self.process = psutil.Process()
        self.started = time.monotonic()
        # Prime psutil's CPU counter; the first call always returns 0.0.
        self.process.cpu_percent(None)

    def snapshot(self) -> dict:
        memory = self.process.memory_info()
        py_current = py_peak = None
        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
            py_current = current / (1024 * 1024)
            py_peak = peak / (1024 * 1024)

        return {
            "rss_mb": round(memory.rss / (1024 * 1024), 2),
            "vms_mb": round(memory.vms / (1024 * 1024), 2),
            "cpu_percent": round(self.process.cpu_percent(None), 2),
            "threads": self.process.num_threads(),
            "uptime_s": round(time.monotonic() - self.started, 1),
            "py_current_mb": (
                round(py_current, 2) if py_current is not None else None
            ),
            "py_peak_mb": round(py_peak, 2) if py_peak is not None else None,
            "tracemalloc": tracemalloc.is_tracing(),
        }
