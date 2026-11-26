from django.templatetags.static import static
from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("about/", views.about, name="about"),
    path("health/", views.health, name="health"),
    path(
        "favicon.ico",
        RedirectView.as_view(url=static("favicon.svg"), permanent=True),
        name="favicon",
    ),
    # Live-run report + exports
    path("api/runs/<int:run_id>/report/", views.api_run_report, name="run_report"),
    path(
        "api/runs/<int:run_id>/report.xlsx",
        views.api_run_report_xlsx,
        name="run_report_export",
    ),
    path(
        "api/runs/<int:run_id>/trades.xlsx",
        views.api_run_trades_xlsx,
        name="run_trades_export",
    ),
    # Data Lab
    path("api/lab/jobs/", views.api_lab_create, name="lab_job_create"),
    path("api/lab/upload/", views.api_lab_upload, name="lab_upload"),
    path(
        "api/lab/jobs/<str:job_id>/",
        views.api_lab_job,
        name="lab_job_status",
    ),
    path(
        "api/lab/jobs/<str:job_id>/result/",
        views.api_lab_result,
        name="lab_job_result",
    ),
    path(
        "api/lab/jobs/<str:job_id>/orders.xlsx",
        views.api_lab_orders,
        name="lab_job_orders",
    ),
    path(
        "api/lab/jobs/<str:job_id>/trades.xlsx",
        views.api_lab_trades,
        name="lab_job_trades",
    ),
    path(
        "api/lab/jobs/<str:job_id>/report.xlsx",
        views.api_lab_report,
        name="lab_job_report",
    ),
    path(
        "api/lab/jobs/<str:job_id>/cancel/",
        views.api_lab_cancel,
        name="lab_job_cancel",
    ),
]
