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
    latencies_ms: list[float] = None

    def __post_init__(self) -> None:
        if self.latencies_ms is None:
            self.latencies_ms = []

    def reset(self) -> None:
        self.orders = 0
        self.trades = 0
        self.volume = 0
        self.match_ms_total = 0.0
        self.match_ms_max = 0.0
        self.heap_pushes = 0
        self.heap_pops = 0
        self.iterations = 0
        self.latencies_ms = []

    def record(self, result) -> None:
        self.orders += 1
        self.trades += len(result.fills)
        self.volume += sum(fill.quantity for fill in result.fills)
        self.match_ms_total += result.stats.elapsed_ms
        self.match_ms_max = max(self.match_ms_max, result.stats.elapsed_ms)
        self.heap_pushes += result.stats.pushes
        self.heap_pops += result.stats.pops
        self.iterations += result.stats.iterations
        self.latencies_ms.append(result.stats.elapsed_ms)

    @staticmethod
    def _percentile(values: list[float], fraction: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = min(
            len(ordered) - 1,
            max(0, int(round((len(ordered) - 1) * fraction))),
        )
        return ordered[index]

    def to_dict(self) -> dict:
        average = self.match_ms_total / self.orders if self.orders else 0.0
        return {
            "orders": self.orders,
            "trades": self.trades,
            "volume": self.volume,
            "match_ms_avg": round(average, 4),
            "match_ms_p50": round(self._percentile(self.latencies_ms, 0.50), 4),
            "match_ms_p95": round(self._percentile(self.latencies_ms, 0.95), 4),
            "match_ms_p99": round(self._percentile(self.latencies_ms, 0.99), 4),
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
        return {
            "rss_mb": round(rss_mb, 2),
            "peak_rss_mb": round(self.peak_rss_mb, 2),
            "vms_mb": round(memory.vms / (1024 * 1024), 2),
            "cpu_percent": round(self.process.cpu_percent(None), 2),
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
