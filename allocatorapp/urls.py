from django.urls import path
from . import views


urlpatterns = [
    path('', views.home),
    path('resources/create/', views.resource_create, name='resource_create'),
    path("exchange-upload/", views.exchange_upload, name="exchange_upload"),
]