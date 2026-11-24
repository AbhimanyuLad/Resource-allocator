from channels.generic.websocket import AsyncWebsocketConsumer
import json
from .exchange_service import process_order
from channels.db import database_sync_to_async


class ExchangeConsumer(AsyncWebsocketConsumer):
    queue = []

    async def connect(self):
        await self.accept()

        await self.send(text_data=json.dumps({ "message": "WebSocket connected successfully"}))

    async def disconnect(self, close_code):
        print("WebSocket disconnected")

    async def receive(self, text_data):
        print("Raw WebSocket data:", text_data)

        data = json.loads(text_data)

        print("Parsed data:", data)
        print("Data type:", type(data))
        print("Available keys:", list(data.keys()))

        result = await database_sync_to_async(process_order)(data)

        await self.send(text_data=json.dumps({
            "success": True,
            "type": "ack",
            "row_number": data["row_number"],
            "order_id": result["order_id"],
            "trades": result["trades"]
    }))

        