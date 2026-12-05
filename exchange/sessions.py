"""Session creation, bulk processing, replay timeline, and reporting.

The flow
--------
1. The upload view stores the workbook under ``media/sessions/<id>/source.xlsx``
   and creates a ``Session`` row with status ``PROCESSING``.
2. A background worker parses the workbook, matches every order through
   ``analysis.analyze_orders`` (the same heap engine as before), and writes one
   compact JSON line per order to ``timeline.jsonl``.
3. The worker bulk-inserts ``Order`` and ``Trade`` rows, writes
   ``analysis.json`` (KPI summary, Market Map, report), and marks the session
   ``READY``.
4. The browser streams ``timeline.jsonl`` and replays it locally. Because the
   expensive matching already happened, the player can pause, scrub backwards,
   jump to the end, and replay without another server round trip per order.

Why bulk writes?
----------------
The old live path persisted one order at a time over a WebSocket. That is a
useful demo of a live system, but it is the wrong shape for a 100,000-row file.
Here the engine runs at full speed in memory and the database receives a few
large batches. The replay file is the only per-order artifact.
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections, transaction
from django.urls import reverse
from django.utils import timezone

from .lab.analysis import analyze_orders
from .lab.generator import BUY
from .lab.parser import LabParseError, parse_workbook
from .lab.timing import aware_utc, wall_clock_ms
from .models import Order, Resource, Session, TelemetrySample, Trade
from .telemetry import ProcessTelemetry

logger = logging.getLogger(__name__)

TIMELINE_VERSION = 1
TWO_PLACES = Decimal("0.01")


# ---------------------------------------------------------------------------
# Paths and public helpers
# ---------------------------------------------------------------------------
def session_directory(session: Session) -> Path:
    """Return (and create) ``media/sessions/<session id>/``."""
    path = Path(settings.EXCHANGE_SESSION_DIR) / str(session.pk)
    path.mkdir(parents=True, exist_ok=True)
    return path


def timeline_path(session: Session) -> Path:
    return session_directory(session) / "timeline.jsonl"


def analysis_path(session: Session) -> Path:
    return session_directory(session) / "analysis.json"


def source_path(session: Session) -> Path:
    return session_directory(session) / "source.xlsx"


def session_payload(session: Session) -> dict:
    """The JSON shape used by upload, status polling, and the session list."""
    return {
        "id": session.pk,
        "name": session.display_name,
        "file_name": session.file_name,
        "status": session.status,
        "stage": session.stage,
        "progress": session.progress,
        "message": session.message,
        "error": session.error,
        "error_details": session.error_details,
        "total_rows": session.total_rows,
        "order_count": session.order_count,
        "trade_count": session.trade_count,
        "resource_count": session.resource_count,
        "duration_seconds": session.duration_seconds,
        "summary": session.summary,
        "created_at": session.started_at.isoformat() if session.started_at else None,
        "finished_at": (
            session.finished_at.isoformat() if session.finished_at else None
        ),
        "url": reverse("session_detail", args=[session.pk]),
        "status_url": reverse("session_status", args=[session.pk]),
        "timeline_url": reverse("session_timeline", args=[session.pk]),
        "analysis_url": reverse("session_analysis", args=[session.pk]),
    }


def create_session_from_upload(
    uploaded_file,
    *,
    name: str = "",
    default_resource: str = "DEFAULT",
    session_date: str = "",
) -> Session:
    """Validate an upload, create the session row, and start processing."""
    file_name = Path(uploaded_file.name or "orders.xlsx").name
    if not file_name.lower().endswith(".xlsx"):
        raise ValueError("Sessions accept .xlsx workbooks. Save .xls files as .xlsx first.")

    max_bytes = settings.EXCHANGE_SESSION_MAX_UPLOAD_MB * 1024 * 1024
    if getattr(uploaded_file, "size", 0) > max_bytes:
        raise ValueError(
            f"Workbook is larger than the {settings.EXCHANGE_SESSION_MAX_UPLOAD_MB} MB limit."
        )

    session = Session.objects.create(
        name=(name or "").strip()[:140],
        file_name=file_name[:255],
        message="Upload received. Waiting for the worker…",
    )
    destination = source_path(session)
    try:
        with open(destination, "wb") as handle:
            for chunk in uploaded_file.chunks():
                handle.write(chunk)
    except Exception:
        _fail_session(
            session.pk,
            "The workbook could not be stored on disk.",
            [],
        )
        raise

    _start_worker(
        session.pk,
        default_resource=default_resource,
        session_date=session_date,
    )
    if getattr(settings, "EXCHANGE_SESSION_SYNC", False):
        # The inline test/job path has already finished; refresh so callers
        # see READY/FAILED rather than the initial PROCESSING row.
        session.refresh_from_db()
    return session


def create_session_from_path(
    path: str | Path,
    *,
    file_name: str,
    name: str = "",
    default_resource: str = "DEFAULT",
    session_date: str = "",
    source_kind: str = "generated",
) -> Session:
    """Create a session from a workbook already on disk (the /tool flow)."""
    session = Session.objects.create(
        name=(name or "").strip()[:140],
        file_name=Path(file_name or "orders.xlsx").name[:255],
        source_kind=source_kind,
        message="Workbook received. Waiting for the worker…",
    )
    destination = source_path(session)
    try:
        shutil.copyfile(path, destination)
    except Exception:
        _fail_session(
            session.pk,
            "The generated workbook could not be copied into the session.",
            [],
        )
        raise
    _start_worker(
        session.pk,
        default_resource=default_resource,
        session_date=session_date,
    )
    if getattr(settings, "EXCHANGE_SESSION_SYNC", False):
        session.refresh_from_db()
    return session


def _start_worker(session_id: int, **kwargs) -> None:
    """Run the worker in a thread, or inline when the test setting is on.

    ``TestCase`` wraps each test in a transaction.  A separate thread uses a
    separate database connection and would not see the uncommitted session row,
    so tests set ``EXCHANGE_SESSION_SYNC=True`` and process inline.
    """
    if getattr(settings, "EXCHANGE_SESSION_SYNC", False):
        process_session(session_id, **kwargs)
        return
    thread = threading.Thread(
        target=process_session,
        args=(session_id,),
        kwargs=kwargs,
        name=f"session-{session_id}",
        daemon=True,
    )
    thread.start()


# ---------------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------------
def process_session(
    session_id: int,
    *,
    default_resource: str = "DEFAULT",
    session_date: str = "",
) -> None:
    """Parse, match, persist, and finalise one session. Never raises.

    In production this runs in a fresh thread, so it opens its own database
    connection and closes it at the end.  Tests run the function inline in the
    request transaction (``EXCHANGE_SESSION_SYNC=True``); closing the shared
    connection there would break Django's ``TestCase`` transaction.
    """
    threaded = not getattr(settings, "EXCHANGE_SESSION_SYNC", False)
    if threaded:
        close_old_connections()
    session = Session.objects.get(pk=session_id)
    telemetry = ProcessTelemetry()
    samples: list[dict] = []
    progress = _SessionProgress(session_id, telemetry, samples)
    wall_started = time.monotonic()
    timings: dict[str, float] = {}

    try:
        session.processing_started_at = timezone.now()
        session.stage = "reading"
        session.message = "Reading the workbook…"
        session.save(update_fields=["processing_started_at", "stage", "message"])
        progress.force("reading", 2, "Reading the workbook…")

        # -- 1. Parse -----------------------------------------------------
        parse_started = time.monotonic()
        orders, meta = parse_workbook(
            source_path(session),
            file_name=session.file_name,
            max_orders=settings.EXCHANGE_SESSION_MAX_ORDERS,
            default_resource=default_resource or "DEFAULT",
            session_date=session_date or None,
            progress_cb=progress.parsing_callback,
        )
        timings["parse_s"] = time.monotonic() - parse_started

        session.total_rows = meta["total_rows"]
        session.resource_count = len(meta["resources"])
        session.sheet_name = meta["sheet_name"]
        session.save(
            update_fields=["total_rows", "resource_count", "sheet_name"]
        )

        orders.sort(key=lambda item: (item.timestamp, item.row_number))
        customers = sorted({order.customer_code for order in orders})
        resources = sorted({order.resource for order in orders})
        customer_index = {name: index for index, name in enumerate(customers)}
        resource_index = {name: index for index, name in enumerate(resources)}

        progress.force(
            "matching",
            25,
            f"Matching {len(orders):,} orders against the heaps…",
            orders=0,
            trades=0,
        )

        # -- 2. Match once + write the replay timeline --------------------
        # The header teaches the client how to decode the compact arrays.
        header = {
            "type": "session",
            "version": TIMELINE_VERSION,
            "file_name": session.file_name,
            "resources": resources,
            "customers": customers,
            "start_ms": wall_clock_ms(orders[0].timestamp),
            "end_ms": wall_clock_ms(orders[-1].timestamp),
            "order_count": len(orders),
        }
        outcomes: list[tuple[str, int, int]] = []
        trade_volume = 0

        matching_started = time.monotonic()
        with open(
            timeline_path(session), "w", encoding="utf-8", buffering=1024 * 1024
        ) as timeline:
            timeline.write(_dump(header) + "\n")

            def record_event(index, order, result):
                """Write one compact replay line and remember its final state."""
                nonlocal trade_volume
                executed = order.quantity - result.order.remaining
                fills = [
                    [
                        fill.buy_order_id,
                        fill.sell_order_id,
                        fill.quantity,
                        round(fill.price, 2),
                    ]
                    for fill in result.fills
                ]
                # [time, customer, resource, side, quantity, price,
                #  executed, remaining, [[buy_seq, sell_seq, qty, price], …]]
                event = [
                    wall_clock_ms(order.timestamp),
                    customer_index[order.customer_code],
                    resource_index[order.resource],
                    1 if order.side == BUY else 0,
                    order.quantity,
                    round(order.price, 2),
                    executed,
                    result.order.remaining,
                    fills,
                ]
                timeline.write(_dump(event) + "\n")
                outcomes.append((result.status, executed, result.order.remaining))
                trade_volume += sum(fill.quantity for fill in result.fills)
                progress.volume = trade_volume

            analysis = analyze_orders(
                orders,
                meta,
                bucket_count=settings.EXCHANGE_MARKET_BUCKETS,
                price_bins=settings.EXCHANGE_MARKET_PRICE_BINS,
                progress_cb=progress.analysis_callback,
                event_cb=record_event,
            )

        timings["matching_s"] = time.monotonic() - matching_started
        trades = analysis.pop("trades")
        summary = analysis["summary"]

        # -- 3. Persist in batches ---------------------------------------
        progress.force(
            "saving",
            82,
            f"Saving {len(orders):,} orders and {len(trades):,} trades…",
            orders=len(orders),
            trades=len(trades),
        )
        save_started = time.monotonic()

        def save_progress(percent: int, message: str) -> None:
            progress.force(
                "saving",
                percent,
                message,
                orders=len(orders),
                trades=len(trades),
            )

        _save_session_rows(
            session,
            orders,
            outcomes,
            trades,
            resource_index.keys(),
            progress_cb=save_progress,
        )
        timings["save_s"] = time.monotonic() - save_started

        # -- 4. Analysis file + report -----------------------------------
        progress.force("reporting", 98, "Building the analytics report…")
        wall_time = time.monotonic() - wall_started
        downloads = {
            "source": reverse("session_source", args=[session.pk]),
            "trades": reverse("session_trades_export", args=[session.pk]),
            "report": reverse("session_report_xport", args=[session.pk]),
        }
        report = build_session_report(
            session,
            analysis,
            samples,
            telemetry,
            timings=timings,
            wall_time=wall_time,
            downloads=downloads,
        )
        analysis.update(
            {
                "mode": "session",
                "source": {
                    "kind": session.source_kind,
                    "file_name": session.file_name,
                    "sheet_name": session.sheet_name,
                },
                "downloads": downloads,
                "report": report,
            }
        )
        analysis_path(session).write_text(
            json.dumps(analysis, separators=(",", ":")), encoding="utf-8"
        )

        # -- 5. Mark ready ------------------------------------------------
        finished = timezone.now()
        Session.objects.filter(pk=session.pk).update(
            status=Session.STATUS_READY,
            stage="ready",
            progress=100,
            message=(
                f"Ready · {len(orders):,} orders · {len(trades):,} trades · "
                f"{len(resources)} resources"
            ),
            order_count=len(orders),
            trade_count=len(trades),
            resource_count=len(resources),
            duration_seconds=float(summary.get("duration_seconds") or 0),
            summary=summary,
            finished_at=finished,
            error="",
            error_details=[],
        )
        progress.force(
            "ready",
            100,
            "Session ready to play.",
            orders=len(orders),
            trades=len(trades),
        )
        logger.info(
            "Session %s ready: %s orders, %s trades in %.1fs",
            session.pk,
            len(orders),
            len(trades),
            wall_time,
        )
    except LabParseError as exc:
        _fail_session(session_id, "Could not read the workbook.", exc.errors)
    except Exception as exc:  # pragma: no cover - defensive worker boundary
        logger.exception("Session %s failed", session_id)
        _fail_session(session_id, f"Session processing failed: {exc}", [])
    finally:
        if threaded:
            close_old_connections()


def _fail_session(session_id: int, message: str, details: list[str]) -> None:
    """Record a failure and remove the half-written replay if there is one."""
    try:
        session = Session.objects.get(pk=session_id)
        Session.objects.filter(pk=session_id).update(
            status=Session.STATUS_FAILED,
            stage="failed",
            progress=0,
            message=message,
            error=message,
            error_details=list(details[:50]),
            finished_at=timezone.now(),
        )
        # A failed session has no player, so don't leave a large partial file
        # or a half-saved set of database rows behind.
        for path in (timeline_path(session), analysis_path(session)):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.debug("Could not remove %s", path, exc_info=True)
        try:
            Trade.objects.filter(session_id=session_id).delete()
            Order.objects.filter(session_id=session_id).delete()
        except Exception:
            logger.debug(
                "Could not clean up partial rows for session %s",
                session_id,
                exc_info=True,
            )
    except Exception:  # pragma: no cover - the database itself is down
        logger.exception("Could not mark session %s failed", session_id)


# ---------------------------------------------------------------------------
# Database bulk insert
# ---------------------------------------------------------------------------
def _save_session_rows(
    session: Session,
    orders,
    outcomes: list[tuple[str, int, int]],
    trades: list[dict],
    resources,
    *,
    progress_cb=None,
) -> None:
    """Insert the whole session with a small number of batched queries.

    ``bulk_create`` does not return primary keys on MySQL, so we read the
    ``(sequence, id)`` map once and use it to point trades at their orders.
    """
    batch_size = max(100, settings.EXCHANGE_SESSION_BATCH_SIZE)
    resource_objects = {
        name: Resource.objects.get_or_create(name=name)[0] for name in resources
    }

    order_rows = []
    for index, order in enumerate(orders, start=1):
        status, executed, remaining = outcomes[index - 1]
        order_rows.append(
            Order(
                session=session,
                sequence=index,
                customer_code=order.customer_code,
                resource=resource_objects[order.resource],
                side=order.side,
                quantity=order.quantity,
                executed_quantity=executed,
                remaining_quantity=remaining,
                price=Decimal(str(order.price)).quantize(
                    TWO_PLACES, rounding=ROUND_HALF_UP
                ),
                status=status,
                simulated_at=aware_utc(order.timestamp),
            )
        )

    # Orders and trades are saved in separate transactions.  That lets the
    # progress callback (which writes to the Session row) become visible to
    # the polling page between the two large inserts instead of waiting for
    # one long transaction to commit.
    with transaction.atomic():
        # A retry should replace, not duplicate, the previous attempt.
        Trade.objects.filter(session=session).delete()
        Order.objects.filter(session=session).delete()
        Order.objects.bulk_create(order_rows, batch_size=batch_size)

    if progress_cb:
        progress_cb(88, f"Saved {len(order_rows):,} orders…")

    sequence_to_pk = dict(
        Order.objects.filter(session=session).values_list("sequence", "pk")
    )
    trade_rows = []
    for index, trade in enumerate(trades, start=1):
        simulated_at = datetime.fromisoformat(trade["simulated_at"])
        trade_rows.append(
            Trade(
                session=session,
                resource=resource_objects[trade["resource"]],
                buy_order_id=sequence_to_pk[trade["buy_order_id"]],
                sell_order_id=sequence_to_pk[trade["sell_order_id"]],
                quantity=trade["quantity"],
                trade_price=Decimal(str(trade["price"])).quantize(
                    TWO_PLACES, rounding=ROUND_HALF_UP
                ),
                simulated_at=aware_utc(simulated_at),
                transaction_reference=f"RE-{session.pk}-{index:08d}",
                transaction_status="COMPLETED",
                transaction_amount=Decimal(str(trade["amount"])).quantize(
                    TWO_PLACES, rounding=ROUND_HALF_UP
                ),
            )
        )

    with transaction.atomic():
        Trade.objects.bulk_create(trade_rows, batch_size=batch_size)
    if progress_cb:
        progress_cb(96, f"Saved {len(trade_rows):,} trades…")


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def build_session_report(
    session: Session,
    analysis: dict,
    samples: list[dict],
    telemetry: ProcessTelemetry,
    *,
    timings: dict,
    wall_time: float,
    downloads: dict,
) -> dict:
    """Build the payload consumed by ``static/js/report.js``."""
    summary = dict(analysis["summary"])
    summary["wall_time_seconds"] = round(wall_time, 3)
    summary["orders_per_second"] = (
        round(summary["orders"] / wall_time, 2) if wall_time else 0
    )
    summary["trades_per_second"] = (
        round(summary["trades"] / wall_time, 2) if wall_time else 0
    )

    last = samples[-1] if samples else {}
    peak_rss = max(
        (sample.get("rss_mb") or 0 for sample in samples),
        default=0,
    )
    peak_py = max(
        (sample.get("py_peak_mb") or 0 for sample in samples),
        default=0,
    )
    cpu_values = [sample.get("cpu_percent") or 0 for sample in samples]
    lifetime = telemetry.snapshot()

    process = {
        "rss_mb": last.get("rss_mb", 0),
        "peak_rss_mb": round(max(peak_rss, last.get("peak_rss_mb", 0)), 2),
        "py_current_mb": last.get("py_current_mb"),
        "py_peak_mb": round(max(peak_py, lifetime.get("py_peak_mb") or 0), 2),
        "cpu_percent": round(sum(cpu_values) / len(cpu_values), 2)
        if cpu_values
        else 0,
        "cpu_user_s": last.get("cpu_user_s", 0),
        "cpu_system_s": last.get("cpu_system_s", 0),
        "threads": last.get("threads", 0),
        "uptime_s": lifetime.get("uptime_s", 0),
        "wall_time_s": round(wall_time, 3),
        "parse_s": round(timings.get("parse_s", 0), 3),
        "matching_s": round(timings.get("matching_s", 0), 3),
        "save_s": round(timings.get("save_s", 0), 3),
        "samples": len(samples),
        "process_lifetime": lifetime,
    }

    return {
        "mode": "session",
        "session_id": session.pk,
        "title": f"Session #{session.pk} · {session.display_name}",
        "run": None,
        "source": {
            "kind": session.source_kind,
            "file_name": session.file_name,
        },
        "summary": summary,
        "matching": analysis["matching"],
        "process": process,
        "resources": analysis["resources"],
        "series": samples,
        "events": analysis.get("events", []),
        "latency_histogram": analysis.get("latency_histogram"),
        "downloads": downloads,
    }


# ---------------------------------------------------------------------------
# Progress + process samples
# ---------------------------------------------------------------------------
class _SessionProgress:
    """Throttled status writes and once-per-second process samples.

    The worker must not turn progress reporting into the bottleneck.  Database
    writes happen at most every 0.7 s, and the session page's 1 s poll is
    plenty to make the bar feel live.
    """

    def __init__(
        self,
        session_id: int,
        telemetry: ProcessTelemetry,
        samples: list[dict],
    ) -> None:
        self.session_id = session_id
        self.telemetry = telemetry
        self.samples = samples
        self.started = time.monotonic()
        self.last_db = 0.0
        self.last_sample = 0.0
        self.orders = 0
        self.trades = 0
        self.volume = 0

    # The parser reports a fraction of rows read.
    def parsing_callback(self, fraction: float) -> None:
        self.update("reading", 2 + fraction * 20, "Reading the workbook…")

    # analyze_orders reports progress plus live order/trade counts.
    def analysis_callback(self, fraction: float, info: dict | None = None) -> None:
        info = info or {}
        if info.get("orders") is not None:
            self.orders = max(self.orders, int(info["orders"]))
        if info.get("trades") is not None:
            self.trades = max(self.trades, int(info["trades"]))
        self.update(
            "matching",
            25 + fraction * 55,
            f"Matching orders… {self.orders:,} processed",
        )

    def update(
        self,
        stage: str,
        progress: float,
        message: str,
        *,
        orders: int | None = None,
        trades: int | None = None,
        force: bool = False,
    ) -> None:
        if orders is not None:
            self.orders = orders
        if trades is not None:
            self.trades = trades
        now = time.monotonic()
        self._sample(now)
        if not force and now - self.last_db < 0.7:
            return
        self.last_db = now
        Session.objects.filter(pk=self.session_id).update(
            stage=stage,
            progress=max(0, min(100, int(round(progress)))),
            message=message[:255],
            order_count=self.orders,
            trade_count=self.trades,
        )

    def force(
        self,
        stage: str,
        progress: float,
        message: str,
        *,
        orders: int | None = None,
        trades: int | None = None,
    ) -> None:
        self.update(
            stage,
            progress,
            message,
            orders=orders,
            trades=trades,
            force=True,
        )

    def _sample(self, now: float) -> None:
        if now - self.last_sample < 1.0:
            return
        self.last_sample = now
        process = self.telemetry.snapshot()
        sample = {
            "t": datetime.now().isoformat(timespec="milliseconds"),
            "elapsed_s": round(now - self.started, 2),
            **process,
            "orders": self.orders,
            "trades": self.trades,
            "volume": self.volume,
            "match_ms_avg": 0,
            "match_ms_p50": 0,
            "match_ms_p95": 0,
            "match_ms_p99": 0,
            "match_ms_max": 0,
            "heap_ops": 0,
            "book_orders": 0,
        }
        self.samples.append(sample)
        try:
            TelemetrySample.objects.create(
                session_id=self.session_id,
                rss_mb=sample.get("rss_mb") or 0,
                py_current_mb=sample.get("py_current_mb"),
                py_peak_mb=sample.get("py_peak_mb"),
                cpu_percent=sample.get("cpu_percent") or 0,
                cpu_user_s=sample.get("cpu_user_s") or 0,
                cpu_system_s=sample.get("cpu_system_s") or 0,
                threads=int(sample.get("threads") or 0),
                orders=self.orders,
                trades=self.trades,
                volume=self.volume,
            )
        except Exception:  # telemetry must never break the session
            logger.debug("Could not store telemetry sample", exc_info=True)


def _dump(value) -> str:
    """Compact JSON, one line per event (smaller than the default separators)."""
    return json.dumps(value, separators=(",", ":"))
