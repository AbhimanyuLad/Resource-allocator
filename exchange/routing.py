from django.urls import path

from .consumers import SessionProgressConsumer

websocket_urlpatterns = [
    path(
        "ws/sessions/<int:session_id>/",
        SessionProgressConsumer.as_asgi(),
    ),
]
