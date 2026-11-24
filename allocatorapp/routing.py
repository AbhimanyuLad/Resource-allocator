from django.urls import path
from .customers import ExchangeConsumer

websocket_urlpatterns = [
    path("ws/exchange/", ExchangeConsumer.as_asgi()),
]