import json
import logging
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from . import exports
from .analytics import build_run_report
from .lab import jobs
from .lab.presets import presets_for_ui
from .models import Run

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------
def dashboard(request):
    initial_view = request.GET.get("view", "live")
    if initial_view not in ("live", "lab"):
        initial_view = "live"
    config = {
        "liveRowLimit": settings.EXCHANGE_LIVE_ROW_LIMIT,
        "liveFileSizeMb": settings.EXCHANGE_LIVE_FILE_SIZE_MB,
        "labMaxOrders": settings.EXCHANGE_LAB_MAX_ORDERS,
        "labMaxUploadMb": settings.EXCHANGE_LAB_MAX_UPLOAD_MB,
        "marketBuckets": settings.EXCHANGE_MARKET_BUCKETS,
        "marketPriceBins": settings.EXCHANGE_MARKET_PRICE_BINS,
        "presets": presets_for_ui(),
    }
    return render(
        request,
        "exchange/dashboard.html",
        {"config": config, "initial_view": initial_view},
    )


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
# Live-run report + exports
# ---------------------------------------------------------------------------
@require_GET
def api_run_report(request, run_id: int):
    get_object_or_404(Run, pk=run_id)
    return JsonResponse(build_run_report(run_id))


@require_GET
def api_run_report_xlsx(request, run_id: int):
    get_object_or_404(Run, pk=run_id)
    return exports.write_report_response(build_run_report(run_id))


@require_GET
def api_run_trades_xlsx(request, run_id: int):
    run = get_object_or_404(Run, pk=run_id)
    return exports.write_live_trades_response(run)


# ---------------------------------------------------------------------------
# Data Lab
# ---------------------------------------------------------------------------
@csrf_protect
@require_POST
def api_lab_create(request):
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
    except (json.JSONDecodeError, ValueError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    analyze = bool(payload.get("analyze", True))
    try:
        job = jobs.create_generate_job(payload, analyze=analyze)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Could not start Data Lab generation")
        return JsonResponse(
            {"error": "Could not start the generation job."}, status=500
        )
    return JsonResponse(jobs.job_snapshot(job), status=201)


@csrf_protect
@require_POST
def api_lab_upload(request):
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"error": "Attach a workbook in the 'file' field."}, status=400)
    if not uploaded.name.lower().endswith(".xlsx"):
        return JsonResponse(
            {
                "error": "Data Lab uploads must be .xlsx workbooks. "
                "Convert legacy .xls files first."
            },
            status=400,
        )
    try:
        job = jobs.create_upload_job(
            uploaded,
            default_resource=request.POST.get("default_resource", "DEFAULT"),
            session_date=request.POST.get("session_date", ""),
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("Could not start Data Lab upload")
        return JsonResponse({"error": "Could not start the upload job."}, status=500)
    return JsonResponse(jobs.job_snapshot(job), status=201)


@require_GET
def api_lab_job(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Data Lab job not found.")
    return JsonResponse(jobs.job_snapshot(job))


@require_GET
def api_lab_result(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Data Lab job not found.")
    result = jobs.get_result(job_id)
    if result is None:
        return JsonResponse(
            {"error": "Job is not complete yet.", "status": job.status},
            status=409,
        )
    return JsonResponse(result)


@require_GET
def api_lab_orders(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Data Lab job not found.")
    found = jobs.get_job_orders_path(job_id)
    if found is None:
        raise Http404("No order file is available for this job.")
    path, filename = found
    if not Path(path).exists():
        raise Http404("Order file is no longer available.")
    return FileResponse(
        open(path, "rb"),
        content_type=exports.XLSX_TYPE,
        as_attachment=True,
        filename=filename or "orders.xlsx",
    )


@require_GET
def api_lab_trades(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Data Lab job not found.")
    trades = jobs.get_trades(job_id)
    if trades is None:
        raise Http404("Trade export is not available for this job.")
    result = job.result or {}
    filename = f"resource-exchange-lab-{job_id[:8]}-trades.xlsx"
    path = Path(job.directory) / filename
    if not path.exists():
        exports.write_lab_trades_file(
            trades, result.get("summary", {}), path
        )
    return FileResponse(
        open(path, "rb"),
        content_type=exports.XLSX_TYPE,
        as_attachment=True,
        filename=filename,
    )


@require_GET
def api_lab_report(request, job_id: str):
    job = jobs.get_job(job_id)
    if job is None:
        raise Http404("Data Lab job not found.")
    result = job.result or {}
    report = result.get("report")
    if not report:
        raise Http404("Report is not available for this job.")
    return exports.write_report_response(report)


@csrf_protect
@require_POST
def api_lab_cancel(request, job_id: str):
    if jobs.get_job(job_id) is None:
        raise Http404("Data Lab job not found.")
    cancelled = jobs.cancel_job(job_id)
    return JsonResponse({"cancelled": cancelled})
