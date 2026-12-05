"""WebSocket progress feed for a processing session.

The replay timeline is still ordinary HTTP (it is a large, seekable file), but
processing progress is a natural fit for a push channel: the worker updates a
few database fields and the browser should see them without polling every
second.

``/ws/sessions/<id>/`` sends a ``session_progress`` message every 0.5 s until
the session becomes ``READY`` or ``FAILED``, then closes.  The session page
falls back to the HTTP status endpoint if a socket cannot connect.
"""

from __future__ import annotations

import asyncio
import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from . import sessions
from .models import Session

logger = logging.getLogger(__name__)


class SessionProgressConsumer(AsyncWebsocketConsumer):
    async def send_json(self, content: dict) -> None:
        await self.send(text_data=json.dumps(content))

    async def connect(self) -> None:
        self.session_id = int(
            self.scope["url_route"]["kwargs"]["session_id"]
        )
        await self.accept()
        self._task = asyncio.create_task(self._stream_progress())

    async def disconnect(self, close_code: int) -> None:
        task = getattr(self, "_task", None)
        # Do not cancel the stream task when it closed the socket itself.
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    @staticmethod
    def _snapshot(session_id: int) -> dict | None:
        session = Session.objects.filter(pk=session_id).first()
        if session is None:
            return None
        return sessions.session_payload(session)

    async def _stream_progress(self) -> None:
        try:
            while True:
                payload = await database_sync_to_async(self._snapshot)(
                    self.session_id
                )
                if payload is None:
                    await self.send_json(
                        {
                            "type": "error",
                            "message": "Session not found.",
                        }
                    )
                    break

                await self.send_json(
                    {"type": "session_progress", **payload}
                )
                if payload["status"] in {
                    Session.STATUS_READY,
                    Session.STATUS_FAILED,
                }:
                    break
                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            raise
        except Exception:
            # The client usually closed the tab; the progress row is still
            # available through the HTTP status endpoint.
            logger.debug("Session progress socket stopped", exc_info=True)
        finally:
            self._task = None
            try:
                await self.close()
            except Exception:
                pass
