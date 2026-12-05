from django.templatetags.static import static
from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    # -- pages ------------------------------------------------------------
    path("", views.home, name="home"),
    path("sessions/", views.sessions_page, name="sessions"),
    path("session/<int:session_id>/", views.session_detail, name="session_detail"),
    path("tool/", views.tool_page, name="tool"),
    path("about/", views.about, name="about"),
    path("health/", views.health, name="health"),
    path(
        "favicon.ico",
        RedirectView.as_view(url=static("favicon.svg"), permanent=True),
        name="favicon",
    ),
    # -- session APIs ------------------------------------------------------
    path("api/sessions/", views.api_session_create, name="session_create"),
    path(
        "api/sessions/from-job/",
        views.api_session_from_job,
        name="session_from_job",
    ),
    path(
        "api/sessions/<int:session_id>/status/",
        views.api_session_status,
        name="session_status",
    ),
    path(
        "api/sessions/<int:session_id>/timeline/",
        views.api_session_timeline,
        name="session_timeline",
    ),
    path(
        "api/sessions/<int:session_id>/analysis/",
        views.api_session_analysis,
        name="session_analysis",
    ),
    path(
        "api/sessions/<int:session_id>/source.xlsx",
        views.api_session_source,
        name="session_source",
    ),
    path(
        "api/sessions/<int:session_id>/trades.xlsx",
        views.api_session_trades,
        name="session_trades_export",
    ),
    path(
        "api/sessions/<int:session_id>/report.xlsx",
        views.api_session_report,
        name="session_report_xport",
    ),
    # -- tool APIs ---------------------------------------------------------
    path("api/tool/jobs/", views.api_tool_create, name="tool_job_create"),
    path(
        "api/tool/jobs/<str:job_id>/",
        views.api_tool_job,
        name="tool_job_status",
    ),
    path(
        "api/tool/jobs/<str:job_id>/orders.xlsx",
        views.api_tool_orders,
        name="tool_job_orders",
    ),
    path(
        "api/tool/jobs/<str:job_id>/cancel/",
        views.api_tool_cancel,
        name="tool_job_cancel",
    ),
]
