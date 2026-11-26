"""In-process job manager for Data Lab generation and analysis.

The demo runs one Daphne process. Jobs live in memory; their generated files
live in a temporary directory. Finished jobs are evicted by age/count.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import psutil
from django.conf import settings
from django.urls import reverse

from .analysis import analyze_orders
from .generator import (
    LabCancelled,
    generate_orders,
    parse_params,
    write_orders_workbook,
)
from .parser import LabParseError, parse_workbook

logger = logging.getLogger(__name__)

_JOBS: dict[str, "LabJob"] = {}
_LOCK = threading.RLock()
_PROCESS = psutil.Process()
_PROCESS.cpu_percent(None)


@dataclass
class LabJob:
    id: str
    mode: str
    source_name: str
    params: dict
    created_at: float
    analyze: bool = True
    status: str = "queued"
    stage: str = "queued"
    progress: int = 0
    message: str = "Queued"
    error: str = ""
    error_details: list[str] = field(default_factory=list)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    directory: str = ""
    orders_path: str | None = None
    source_path: str | None = None
    orders_filename: str = ""
    result: dict | None = None
    trades: list | None = None
    samples: list = field(default_factory=list)
    started_at: float = 0.0
    finished_at: float = 0.0
    _last_sample: float = 0.0
    _timings: dict = field(default_factory=dict)
    current_orders: int = 0
    current_trades: int = 0


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _sample_process(job: LabJob, *, orders: int = 0, trades: int = 0) -> dict:
    memory = _PROCESS.memory_info()
    rss_mb = memory.rss / (1024 * 1024)
    peak_bytes = getattr(memory, "peak_wset", 0) or memory.rss
    py_current = py_peak = None
    try:
        import tracemalloc

        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
            py_current = current / (1024 * 1024)
            py_peak = peak / (1024 * 1024)
    except Exception:
        pass
    cpu = _PROCESS.cpu_times()
    return {
        "t": _now_iso(),
        "elapsed_s": round(time.monotonic() - job.started_at, 2),
        "rss_mb": round(rss_mb, 2),
        "peak_rss_mb": round(max(rss_mb, peak_bytes / (1024 * 1024)), 2),
        "py_current_mb": round(py_current, 2) if py_current is not None else None,
        "py_peak_mb": round(py_peak, 2) if py_peak is not None else None,
        "cpu_percent": round(_PROCESS.cpu_percent(None), 2),
        "cpu_user_s": round(cpu.user, 3),
        "cpu_system_s": round(cpu.system, 3),
        "threads": _PROCESS.num_threads(),
        "orders": orders,
        "trades": trades,
    }


def _update(
    job: LabJob,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress: int | None = None,
    message: str | None = None,
    orders: int | None = None,
    trades: int | None = None,
    force_sample: bool = False,
) -> None:
    with _LOCK:
        if status:
            job.status = status
        if stage:
            job.stage = stage
        if progress is not None:
            job.progress = max(0, min(100, int(progress)))
        if message:
            job.message = message
        if orders is not None:
            job.current_orders = max(job.current_orders, int(orders))
        if trades is not None:
            job.current_trades = max(job.current_trades, int(trades))
        now = time.monotonic()
        should_sample = force_sample or (now - job._last_sample >= 1.0)
        if should_sample:
            job.samples.append(
                _sample_process(
                    job,
                    orders=job.current_orders,
                    trades=job.current_trades,
                )
            )
            job._last_sample = now


def _progress_callback(job: LabJob, stage: str, start: int, span: int):
    def callback(fraction, info=None):
        info = info or {}
        progress = start + span * max(0.0, min(1.0, float(fraction)))
        _update(
            job,
            stage=stage,
            progress=round(progress),
            message=f"{stage.title()}…",
            orders=info.get("orders"),
            trades=info.get("trades"),
        )

    return callback


def _process_snapshot() -> dict:
    memory = _PROCESS.memory_info()
    peak_bytes = getattr(memory, "peak_wset", 0) or memory.rss
    cpu = _PROCESS.cpu_times()
    py_current = py_peak = None
    try:
        import tracemalloc

        if tracemalloc.is_tracing():
            current, peak = tracemalloc.get_traced_memory()
            py_current = current / (1024 * 1024)
            py_peak = peak / (1024 * 1024)
    except Exception:
        pass
    created = _PROCESS.create_time()
    return {
        "rss_mb": round(memory.rss / (1024 * 1024), 2),
        "peak_rss_mb": round(peak_bytes / (1024 * 1024), 2),
        "py_current_mb": round(py_current, 2) if py_current is not None else None,
        "py_peak_mb": round(py_peak, 2) if py_peak is not None else None,
        "cpu_user_s": round(cpu.user, 3),
        "cpu_system_s": round(cpu.system, 3),
        "cpu_percent": round(_PROCESS.cpu_percent(None), 2),
        "threads": _PROCESS.num_threads(),
        "uptime_s": round(time.time() - created, 1),
    }


def _build_downloads(job: LabJob, *, include_report: bool = True) -> dict:
    downloads = {"orders": reverse("lab_job_orders", args=[job.id])}
    if include_report:
        downloads["trades"] = reverse("lab_job_trades", args=[job.id])
        downloads["report"] = reverse("lab_job_report", args=[job.id])
    return downloads


def _build_report(
    job: LabJob,
    analysis: dict,
    *,
    title: str,
    source: dict,
    wall_time: float,
    timings: dict,
    orders_path: str | None,
) -> dict:
    samples = job.samples
    peak_rss = max((sample["rss_mb"] for sample in samples), default=0)
    peak_py = max((sample.get("py_peak_mb") or 0 for sample in samples), default=0)
    cpu_values = [sample["cpu_percent"] for sample in samples]
    last = samples[-1] if samples else {}
    process = {
        "rss_mb": last.get("rss_mb", 0),
        "peak_rss_mb": round(max(peak_rss, last.get("peak_rss_mb", 0)), 2),
        "py_current_mb": last.get("py_current_mb"),
        "py_peak_mb": round(peak_py, 2),
        "cpu_percent": round(sum(cpu_values) / len(cpu_values), 2)
        if cpu_values
        else 0,
        "cpu_user_s": last.get("cpu_user_s", 0),
        "cpu_system_s": last.get("cpu_system_s", 0),
        "threads": last.get("threads", 0),
        "uptime_s": _process_snapshot()["uptime_s"],
        "wall_time_s": round(wall_time, 3),
        "generation_s": round(timings.get("generation", 0), 3),
        "write_s": round(timings.get("write", 0), 3),
        "parse_s": round(timings.get("parse", 0), 3),
        "analysis_s": round(timings.get("analysis", 0), 3),
        "samples": len(samples),
        "process_lifetime": _process_snapshot(),
    }
    summary = dict(analysis["summary"])
    summary["wall_time_seconds"] = round(wall_time, 3)
    summary["orders_per_second"] = (
        round(analysis["summary"]["orders"] / wall_time, 2) if wall_time else 0
    )
    summary["trades_per_second"] = (
        round(analysis["summary"]["trades"] / wall_time, 2) if wall_time else 0
    )
    report = {
        "mode": "lab",
        "title": title,
        "run": None,
        "source": source,
        "summary": summary,
        "matching": analysis["matching"],
        "process": process,
        "resources": analysis["resources"],
        "series": samples,
        "events": analysis.get("events", []),
        "latency_histogram": analysis.get("latency_histogram"),
        "downloads": _build_downloads(job, include_report=True),
    }
    return report


def _run_generate(job: LabJob, params, analyze: bool) -> None:
    try:
        job.started_at = time.monotonic()
        _update(
            job,
            status="running",
            stage="generating",
            progress=1,
            message="Generating synthetic orders…",
            force_sample=True,
        )
        t0 = time.monotonic()
        orders, meta = generate_orders(
            params,
            progress_cb=_progress_callback(job, "generating", 0, 30),
            cancel_event=job.cancel_event,
        )
        generation_s = time.monotonic() - t0
        _update(
            job,
            status="running",
            stage="writing",
            progress=31,
            message="Writing the workbook…",
            orders=len(orders),
            force_sample=True,
        )

        filename = f"resource-exchange-{len(orders)}-orders-seed-{params.seed}.xlsx"
        path = Path(job.directory) / filename
        t0 = time.monotonic()
        write_orders_workbook(
            path,
            orders,
            meta,
            progress_cb=_progress_callback(job, "writing", 31, 14),
            cancel_event=job.cancel_event,
        )
        write_s = time.monotonic() - t0
        job.orders_path = str(path)
        job.orders_filename = filename
        meta["file_name"] = filename

        result = _finish_analysis(
            job,
            orders,
            meta,
            analyze=analyze,
            start_progress=46,
            end_progress=90,
            timings={"generation": generation_s, "write": write_s},
            title=f"Data Lab · {len(orders):,} orders · seed {params.seed}",
            source={"kind": "generated", "file_name": filename, "seed": params.seed},
        )
        job.result = result
        job.finished_at = time.monotonic()
        _update(
            job,
            status="done",
            stage="done",
            progress=100,
            message="Analysis complete." if analyze else "Workbook ready.",
            orders=result["summary"]["orders"],
            trades=result["summary"]["trades"],
            force_sample=True,
        )
    except LabCancelled:
        _fail(job, "cancelled", "The job was cancelled.")
    except LabParseError as exc:
        _fail(job, "failed", "Could not parse the workbook.", exc.errors)
    except ValueError as exc:
        _fail(job, "failed", str(exc))
    except Exception as exc:
        logger.exception("Data Lab generation failed")
        _fail(job, "failed", f"Unexpected error: {exc}")


def _run_upload(job: LabJob) -> None:
    try:
        job.started_at = time.monotonic()
        _update(
            job,
            status="running",
            stage="parsing",
            progress=1,
            message="Reading the workbook…",
            force_sample=True,
        )
        t0 = time.monotonic()
        orders, meta = parse_workbook(
            job.source_path,
            file_name=job.source_name,
            max_orders=settings.EXCHANGE_LAB_MAX_ORDERS,
            default_resource=job.params.get("default_resource", "DEFAULT"),
            session_date=job.params.get("session_date"),
            progress_cb=_progress_callback(job, "parsing", 0, 28),
            cancel_event=job.cancel_event,
        )
        parse_s = time.monotonic() - t0
        meta["file_name"] = job.source_name
        meta["params"] = {
            "source": "upload",
            "file_name": job.source_name,
            "resources": meta.get("resources", []),
        }
        job.orders_path = job.source_path
        job.orders_filename = job.source_name

        result = _finish_analysis(
            job,
            orders,
            meta,
            analyze=True,
            start_progress=30,
            end_progress=90,
            timings={"parse": parse_s},
            title=f"Data Lab · {job.source_name}",
            source={"kind": "upload", "file_name": job.source_name},
        )
        job.result = result
        job.finished_at = time.monotonic()
        _update(
            job,
            status="done",
            stage="done",
            progress=100,
            message="Analysis complete.",
            orders=result["summary"]["orders"],
            trades=result["summary"]["trades"],
            force_sample=True,
        )
    except LabCancelled:
        _fail(job, "cancelled", "The job was cancelled.")
    except LabParseError as exc:
        _fail(job, "failed", "Could not parse the workbook.", exc.errors)
    except Exception as exc:
        logger.exception("Data Lab upload failed")
        _fail(job, "failed", f"Unexpected error: {exc}")


def _finish_analysis(
    job: LabJob,
    orders,
    meta: dict,
    *,
    analyze: bool,
    start_progress: int,
    end_progress: int,
    timings: dict,
    title: str,
    source: dict,
) -> dict:
    if not analyze:
        summary = {
            "orders": len(orders),
            "trades": 0,
            "volume": 0,
            "duration_seconds": 0,
            "orders_per_second": 0,
            "trades_per_second": 0,
        }
        result = {
            "mode": "lab",
            "summary": summary,
            "matching": {},
            "resources": [],
            "market": {},
            "trade_sample": [],
            "events": meta.get("events", []),
            "params": meta.get("params", {}),
            "source": source,
            "report": None,
            "downloads": _build_downloads(job, include_report=False),
        }
        return result

    _update(
        job,
        status="running",
        stage="analyzing",
        progress=start_progress,
        message="Matching orders against the heaps…",
        orders=0,
        force_sample=True,
    )
    t0 = time.monotonic()
    analysis = analyze_orders(
        orders,
        meta,
        bucket_count=settings.EXCHANGE_MARKET_BUCKETS,
        price_bins=settings.EXCHANGE_MARKET_PRICE_BINS,
        progress_cb=_progress_callback(
            job, "analyzing", start_progress, end_progress - start_progress
        ),
        cancel_event=job.cancel_event,
    )
    timings["analysis"] = time.monotonic() - t0
    trades = analysis.pop("trades")
    job.trades = trades

    wall_time = time.monotonic() - job.started_at
    report = _build_report(
        job,
        analysis,
        title=title,
        source=source,
        wall_time=wall_time,
        timings=timings,
        orders_path=job.orders_path,
    )
    analysis["report"] = report
    analysis["downloads"] = _build_downloads(job, include_report=True)
    analysis["mode"] = "lab"
    analysis["source"] = source
    return analysis


def _fail(
    job: LabJob,
    status: str,
    message: str,
    details: list[str] | None = None,
) -> None:
    job.finished_at = time.monotonic()
    with _LOCK:
        job.status = status
        job.stage = "done"
        job.message = message
        job.error = message
        job.error_details = list(details or [])
        job.progress = max(job.progress, 0)
        job.samples.append(_sample_process(job))


def _evict_old_jobs() -> None:
    with _LOCK:
        max_jobs = max(1, getattr(settings, "EXCHANGE_LAB_MAX_JOBS", 5))
        ttl = max(60, getattr(settings, "EXCHANGE_LAB_JOB_TTL_MINUTES", 60) * 60)
        now = time.time()
        removable = [
            job
            for job in _JOBS.values()
            if job.status in {"done", "failed", "cancelled"}
            and now - job.finished_at > ttl
        ]
        for job in removable:
            _JOBS.pop(job.id, None)
            shutil.rmtree(job.directory, ignore_errors=True)

        finished = sorted(
            (job for job in _JOBS.values() if job.status in {"done", "failed", "cancelled"}),
            key=lambda item: item.finished_at,
        )
        active_count = sum(
            1 for job in _JOBS.values() if job.status in {"queued", "running"}
        )
        allowed_finished = max(0, max_jobs - active_count)
        for job in finished[: max(0, len(finished) - allowed_finished)]:
            _JOBS.pop(job.id, None)
            shutil.rmtree(job.directory, ignore_errors=True)


def create_generate_job(params: dict, analyze: bool = True) -> LabJob:
    parsed = parse_params(
        params, max_orders=settings.EXCHANGE_LAB_MAX_ORDERS
    )
    _evict_old_jobs()
    job_id = uuid.uuid4().hex
    directory = tempfile.mkdtemp(prefix="re-lab-")
    job = LabJob(
        id=job_id,
        mode="generate",
        source_name="generated",
        params=parsed.to_dict(),
        created_at=time.time(),
        analyze=analyze,
        directory=directory,
    )
    with _LOCK:
        _JOBS[job_id] = job
    thread = threading.Thread(
        target=_run_generate, args=(job, parsed, analyze), daemon=True
    )
    thread.start()
    return job


def create_upload_job(
    uploaded_file,
    *,
    default_resource: str = "DEFAULT",
    session_date: str = "",
) -> LabJob:
    max_bytes = settings.EXCHANGE_LAB_MAX_UPLOAD_MB * 1024 * 1024
    if uploaded_file.size > max_bytes:
        raise ValueError(
            f"Workbook is larger than the {settings.EXCHANGE_LAB_MAX_UPLOAD_MB} MB upload limit."
        )
    _evict_old_jobs()
    job_id = uuid.uuid4().hex
    directory = tempfile.mkdtemp(prefix="re-lab-")
    source_name = Path(uploaded_file.name or "orders.xlsx").name
    source_path = Path(directory) / source_name
    with open(source_path, "wb") as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)

    job = LabJob(
        id=job_id,
        mode="upload",
        source_name=source_name,
        params={
            "source": "upload",
            "file_name": source_name,
            "default_resource": default_resource,
            "session_date": session_date,
        },
        created_at=time.time(),
        directory=directory,
        source_path=str(source_path),
    )
    with _LOCK:
        _JOBS[job_id] = job
    thread = threading.Thread(target=_run_upload, args=(job,), daemon=True)
    thread.start()
    return job


def get_job(job_id: str) -> LabJob | None:
    with _LOCK:
        return _JOBS.get(job_id)


def job_snapshot(job: LabJob) -> dict:
    with _LOCK:
        downloads = (job.result or {}).get("downloads", {})
        return {
            "job_id": job.id,
            "mode": job.mode,
            "status": job.status,
            "stage": job.stage,
            "progress": job.progress,
            "message": job.message,
            "error": job.error,
            "error_details": job.error_details,
            "source_name": job.source_name,
            "result_url": reverse("lab_job_result", args=[job.id]),
            "downloads": downloads,
        }


def get_result(job_id: str) -> dict | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None or job.status != "done":
            return None
        return job.result


def get_trades(job_id: str) -> list[dict] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        return job.trades if job is not None else None


def get_job_orders_path(job_id: str) -> tuple[Path, str] | None:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None or not job.orders_path:
            return None
        return Path(job.orders_path), job.orders_filename


def cancel_job(job_id: str) -> bool:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None or job.status in {"done", "failed", "cancelled"}:
            return False
        job.cancel_event.set()
        job.message = "Cancelling…"
        return True
