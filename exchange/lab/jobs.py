"""Background workbook-generation jobs for the /tool page.

Generating 150,000 synthetic orders takes tens of seconds, so the browser
starts a job and polls its progress.  The finished workbook is written to a
temporary directory and can either be downloaded or handed straight to the
session processor, which copies it into ``media/sessions/<id>/`` and matches
it.

Jobs are intentionally small and in-process: this is a teaching demo, not a
production queue.
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from django.conf import settings
from django.urls import reverse

from .generator import (
    LabCancelled,
    generate_orders,
    parse_params,
    write_orders_workbook,
)

logger = logging.getLogger(__name__)

_JOBS: dict[str, "LabJob"] = {}
_LOCK = threading.RLock()


@dataclass
class LabJob:
    id: str
    params: dict
    created_at: float
    status: str = "queued"
    stage: str = "queued"
    progress: int = 0
    message: str = "Queued"
    error: str = ""
    cancel_event: threading.Event = field(default_factory=threading.Event)
    directory: str = ""
    orders_path: str | None = None
    orders_filename: str = ""
    order_count: int = 0
    started_at: float = 0.0
    finished_at: float = 0.0


def _update(
    job: LabJob,
    *,
    status: str | None = None,
    stage: str | None = None,
    progress: int | None = None,
    message: str | None = None,
    order_count: int | None = None,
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
        if order_count is not None:
            job.order_count = max(0, int(order_count))


def _progress_callback(job: LabJob, stage: str, start: int, span: int):
    def callback(fraction, info=None):
        info = info or {}
        _update(
            job,
            stage=stage,
            progress=round(start + span * max(0.0, min(1.0, float(fraction)))),
            message=f"{stage.title()}…",
            order_count=info.get("orders"),
        )

    return callback


def _run_generate(job: LabJob, params) -> None:
    try:
        job.started_at = time.monotonic()
        _update(
            job,
            status="running",
            stage="generating",
            progress=2,
            message="Generating synthetic orders…",
        )
        orders, meta = generate_orders(
            params,
            progress_cb=_progress_callback(job, "generating", 2, 48),
            cancel_event=job.cancel_event,
        )

        _update(
            job,
            status="running",
            stage="writing",
            progress=52,
            message="Writing the workbook…",
            order_count=len(orders),
        )
        filename = f"resource-exchange-{len(orders)}-orders-seed-{params.seed}.xlsx"
        path = Path(job.directory) / filename
        write_orders_workbook(
            path,
            orders,
            meta,
            progress_cb=_progress_callback(job, "writing", 52, 44),
            cancel_event=job.cancel_event,
        )
        job.orders_path = str(path)
        job.orders_filename = filename
        job.order_count = len(orders)
        job.finished_at = time.monotonic()
        _update(
            job,
            status="done",
            stage="done",
            progress=100,
            message=f"Workbook ready · {len(orders):,} orders.",
            order_count=len(orders),
        )
    except LabCancelled:
        _fail(job, "cancelled", "The generation job was cancelled.")
    except Exception as exc:
        logger.exception("Order generation failed")
        _fail(job, "failed", f"Generation failed: {exc}")


def _fail(job: LabJob, status: str, message: str) -> None:
    job.finished_at = time.monotonic()
    with _LOCK:
        job.status = status
        job.stage = "done"
        job.message = message
        job.error = message


def _evict_old_jobs() -> None:
    """Keep a handful of recent jobs and release their temp directories."""
    with _LOCK:
        max_jobs = max(1, getattr(settings, "EXCHANGE_LAB_MAX_JOBS", 5))
        ttl = max(
            60,
            getattr(settings, "EXCHANGE_LAB_JOB_TTL_MINUTES", 60) * 60,
        )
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
            (
                job
                for job in _JOBS.values()
                if job.status in {"done", "failed", "cancelled"}
            ),
            key=lambda item: item.finished_at,
        )
        active_count = sum(
            1 for job in _JOBS.values() if job.status in {"queued", "running"}
        )
        allowed_finished = max(0, max_jobs - active_count)
        for job in finished[: max(0, len(finished) - allowed_finished)]:
            _JOBS.pop(job.id, None)
            shutil.rmtree(job.directory, ignore_errors=True)


def create_generate_job(payload: dict) -> LabJob:
    """Validate parameters and start a workbook-generation thread."""
    parsed = parse_params(
        payload,
        max_orders=settings.EXCHANGE_LAB_MAX_ORDERS,
    )
    _evict_old_jobs()
    job_id = uuid.uuid4().hex
    directory = tempfile.mkdtemp(prefix="re-tool-")
    job = LabJob(
        id=job_id,
        params=parsed.to_dict(),
        created_at=time.time(),
        directory=directory,
    )
    with _LOCK:
        _JOBS[job_id] = job
    threading.Thread(
        target=_run_generate,
        args=(job, parsed),
        name=f"tool-{job_id[:8]}",
        daemon=True,
    ).start()
    return job


def get_job(job_id: str) -> LabJob | None:
    with _LOCK:
        return _JOBS.get(job_id)


def job_snapshot(job: LabJob) -> dict:
    with _LOCK:
        downloads = {}
        if job.orders_path:
            downloads["orders"] = reverse("tool_job_orders", args=[job.id])
        return {
            "job_id": job.id,
            "status": job.status,
            "stage": job.stage,
            "progress": job.progress,
            "message": job.message,
            "error": job.error,
            "order_count": job.order_count,
            "params": job.params,
            "downloads": downloads,
        }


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
