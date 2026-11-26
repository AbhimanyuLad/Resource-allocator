"""URL configuration for the Resource Exchange project."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("exchange.urls")),
]
