"""HTTP pages and JSON APIs for the session-based exchange."""

import json
import logging
from pathlib import Path

from django.conf import settings
from django.db.models import Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from . import exports, sessions
from .lab import jobs
from .lab.presets import presets_for_ui
from .models import Session

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
@never_cache
def home(request):
    """Landing page: what the project is and how to get into a session."""
    ready = Session.objects.filter(status=Session.STATUS_READY)
    totals = ready.aggregate(
        orders=Sum("order_count"),
        trades=Sum("trade_count"),
    )
    return render(
        request,
        "exchange/home.html",
        {
            "active_page": "home",
            "session_count": ready.count(),
            "order_total": totals["orders"] or 0,
            "trade_total": totals["trades"] or 0,
            "recent_sessions": ready.order_by("-started_at")[:4],
        },
    )


@never_cache
def sessions_page(request):
    """Session list plus the workbook uploader."""
    return render(
        request,
        "exchange/sessions.html",
        {
            "active_page": "sessions",
            # Legacy live runs have no replay timeline; keep them in the
            # database but out of the session browser.
            "sessions": Session.objects.exclude(stage="legacy")[:100],
            "max_upload_mb": settings.EXCHANGE_SESSION_MAX_UPLOAD_MB,
            "max_orders": settings.EXCHANGE_SESSION_MAX_ORDERS,
        },
    )


@never_cache
def session_detail(request, session_id: int):
    """The replay/analytics page for one session."""
    session = get_object_or_404(Session, pk=session_id)
    config = {
        "sessionId": session.pk,
        "statusUrl": reverse("session_status", args=[session.pk]),
        "timelineUrl": reverse("session_timeline", args=[session.pk]),
        "analysisUrl": reverse("session_analysis", args=[session.pk]),
        "marketBuckets": settings.EXCHANGE_MARKET_BUCKETS,
        "marketPriceBins": settings.EXCHANGE_MARKET_PRICE_BINS,
        "initial": sessions.session_payload(session),
    }
    return render(
        request,
        "exchange/session.html",
        {
            "active_page": "sessions",
            "session": session,
            "config": config,
        },
    )


@never_cache
def tool_page(request):
    """The synthetic order-workbook generator."""
    config = {
        "presets": presets_for_ui(),
        "maxOrders": settings.EXCHANGE_LAB_MAX_ORDERS,
        "maxJobs": settings.EXCHANGE_LAB_MAX_JOBS,
        "maxUploadMb": settings.EXCHANGE_SESSION_MAX_UPLOAD_MB,
    }
    return render(
        request,
        "exchange/tool.html",
        {"active_page": "tool", "config": config},
    )


@never_cache
def about(request):
    return render(
        request,
        "exchange/about.html",
        {
            "author_name": "Abhimanyu Lad",
            "author_url": "https://www.linkedin.com/in/abhimanyu-lad/",
            "active_page": "about",
        },
    )


def health(request):
    return JsonResponse({"status": "ok", "app": "Resource Exchange"})


# ---------------------------------------------------------------------------
# Session APIs
# ---------------------------------------------------------------------------
@csrf_protect
@require_POST
def api_session_create(request):
    """Upload a workbook and start processing it as a session."""
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse(
            {"error": "Attach a workbook in the 'file' field."}, status=400
        )
    try:
        session = sessions.create_session_from_upload(
            uploaded,
            name=request.POST.get("name", ""),
            default_resource=request.POST.get("default_resource", "DEFAULT"),
            session_date=request.POST.get("session_date", ""),
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Could not create a session from the upload")
        return JsonResponse(
            {"error": "Could not store the workbook."}, status=500
        )
    return JsonResponse(sessions.session_payload(session), status=201)


@csrf_protect
@require_POST
def api_session_from_job(request):
    """Turn a generated /tool workbook into a session without re-uploading."""
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
    except (json.JSONDecodeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    job_id = str(payload.get("job_id") or "").strip()
    if not job_id:
        return JsonResponse({"error": "job_id is required."}, status=400)
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Generation job not found.")
    if job.status != "done":
        return JsonResponse(
            {"error": "The workbook is not ready yet.", "status": job.status},
            status=409,
        )
    found = jobs.get_job_orders_path(job_id)
    if found is None or not found[0].exists():
        raise Http404("The generated workbook is no longer available.")

    path, filename = found
    try:
        session = sessions.create_session_from_path(
            path,
            file_name=filename,
            name=payload.get("name", ""),
            default_resource=payload.get("default_resource", "DEFAULT"),
            session_date=payload.get("session_date", ""),
            source_kind="generated",
        )
    except Exception:
        logger.exception("Could not create a session from the generated workbook")
        return JsonResponse(
            {"error": "Could not start the session."}, status=500
        )
    return JsonResponse(sessions.session_payload(session), status=201)


@never_cache
@require_GET
def api_session_status(request, session_id: int):
    session = get_object_or_404(Session, pk=session_id)
    return JsonResponse(sessions.session_payload(session))


@never_cache
@require_GET
def api_session_timeline(request, session_id: int):
    """Stream the compact JSONL replay file.

    The session page reads this response with a ``ReadableStream`` and starts
    replaying the lines as they arrive.
    """
    session = get_object_or_404(Session, pk=session_id)
    path = sessions.timeline_path(session)
    if not session.is_ready or not path.exists():
        raise Http404("The replay timeline is not available.")
    return FileResponse(
        open(path, "rb"),
        content_type="application/x-ndjson",
    )


@never_cache
@require_GET
def api_session_analysis(request, session_id: int):
    session = get_object_or_404(Session, pk=session_id)
    path = sessions.analysis_path(session)
    if not session.is_ready or not path.exists():
        raise Http404("The session analysis is not available.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception("Could not read analysis for session %s", session_id)
        raise Http404("The session analysis could not be read.")
    return JsonResponse(payload)


@never_cache
@require_GET
def api_session_source(request, session_id: int):
    session = get_object_or_404(Session, pk=session_id)
    path = sessions.source_path(session)
    if not path.exists():
        raise Http404("The source workbook is no longer available.")
    return FileResponse(
        open(path, "rb"),
        content_type=exports.XLSX_TYPE,
        as_attachment=True,
        filename=session.file_name or "orders.xlsx",
    )


@never_cache
@require_GET
def api_session_trades(request, session_id: int):
    session = get_object_or_404(Session, pk=session_id)
    if not session.is_ready:
        raise Http404("Trades are available after the session is processed.")
    return exports.write_session_trades_response(session)


@never_cache
@require_GET
def api_session_report(request, session_id: int):
    session = get_object_or_404(Session, pk=session_id)
    path = sessions.analysis_path(session)
    if not session.is_ready or not path.exists():
        raise Http404("The report is available after the session is processed.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise Http404("The report could not be read.")
    report = payload.get("report")
    if not report:
        raise Http404("No report is available for this session.")
    return exports.write_report_response(report)


# ---------------------------------------------------------------------------
# Tool APIs (synthetic workbook generation)
# ---------------------------------------------------------------------------
@csrf_protect
@require_POST
def api_tool_create(request):
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
    except (json.JSONDecodeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    try:
        job = jobs.create_generate_job(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Could not start workbook generation")
        return JsonResponse(
            {"error": "Could not start the generation job."}, status=500
        )
    return JsonResponse(jobs.job_snapshot(job), status=201)


@never_cache
@require_GET
def api_tool_job(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Generation job not found.")
    return JsonResponse(jobs.job_snapshot(job))


@never_cache
@require_GET
def api_tool_orders(request, job_id: str):
    found = jobs.get_job_orders_path(job_id)
    if found is None:
        raise Http404("The workbook is not ready yet.")
    path, filename = found
    if not Path(path).exists():
        raise Http404("The workbook is no longer available.")
    return FileResponse(
        open(path, "rb"),
        content_type=exports.XLSX_TYPE,
        as_attachment=True,
        filename=filename or "orders.xlsx",
    )


@csrf_protect
@require_POST
def api_tool_cancel(request, job_id: str):
    if jobs.get_job(job_id) is None:
        raise Http404("Generation job not found.")
    return JsonResponse({"cancelled": jobs.cancel_job(job_id)})
