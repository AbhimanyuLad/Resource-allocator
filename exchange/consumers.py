"""WebSocket consumer for the live exchange dashboard."""

from __future__ import annotations

import asyncio
import json
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from .services import ExchangeService

logger = logging.getLogger(__name__)


class ExchangeConsumer(AsyncWebsocketConsumer):
    async def send_json(self, content: dict) -> None:
        await self.send(text_data=json.dumps(content))

    async def connect(self) -> None:
        await self.accept()
        self.service = ExchangeService.get()
        self._telemetry_task = asyncio.create_task(self._telemetry_loop())
        await self.send_json(
            {
                "type": "connected",
                "service": "Resource Exchange",
                "telemetry_interval_ms": settings.EXCHANGE_TELEMETRY_INTERVAL_MS,
            }
        )

    async def disconnect(self, close_code: int) -> None:
        task = getattr(self, "_telemetry_task", None)
        if task is not None:
            task.cancel()

    async def _telemetry_loop(self) -> None:
        interval = max(settings.EXCHANGE_TELEMETRY_INTERVAL_MS, 100) / 1000
        try:
            while True:
                await asyncio.sleep(interval)
                payload = await database_sync_to_async(self.service.telemetry)()
                await self.send_json(payload)
        except asyncio.CancelledError:
            raise
        except Exception:  # the socket is probably gone
            logger.debug("Telemetry loop stopped", exc_info=True)

    async def receive(self, text_data=None, bytes_data=None) -> None:
        if text_data is None:
            return
        try:
            data = json.loads(text_data)
        except json.JSONDecodeError:
            await self._send_error("Invalid JSON payload.")
            return
        if not isinstance(data, dict):
            await self._send_error("Message must be a JSON object.")
            return

        action = data.get("type")
        try:
            if action == "start":
                payload = await database_sync_to_async(self.service.start_run)(
                    data.get("file_name", ""), data.get("total_rows", 0)
                )
            elif action == "order":
                payload = await database_sync_to_async(self.service.submit_order)(
                    data
                )
            elif action == "finish":
                payload = await database_sync_to_async(self.service.finish_run)()
            elif action == "reset":
                payload = await database_sync_to_async(self.service.reset)()
            elif action == "book":
                payload = await database_sync_to_async(
                    self.service.book_snapshot
                )(data.get("resource", ""))
            elif action == "ping":
                payload = {"type": "pong"}
            else:
                raise ValueError(f"Unknown message type: {action!r}")
            await self.send_json(payload)
        except ValueError as exc:
            await self._send_error(str(exc), data.get("row"))
        except Exception:
            logger.exception("WebSocket exchange error")
            await self._send_error(
                "Server error while processing the request.", data.get("row")
            )

    async def _send_error(self, message: str, row=None) -> None:
        await self.send_json({"type": "error", "row": row, "message": message})
