from django.urls import path

from .consumers import ExchangeConsumer

websocket_urlpatterns = [
    path("ws/exchange/", ExchangeConsumer.as_asgi()),
]
