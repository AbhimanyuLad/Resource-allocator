"""
ASGI config for the Resource Exchange project.

HTTP handles pages, the timeline stream, and exports. The small WebSocket
channel at ``/ws/sessions/<id>/`` pushes processing progress updates.
"""

import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "resource_exchange.settings")

from django.core.asgi import get_asgi_application

django_asgi_app = get_asgi_application()

from channels.routing import ProtocolTypeRouter, URLRouter
from exchange.routing import websocket_urlpatterns

application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": URLRouter(websocket_urlpatterns),
    }
)
