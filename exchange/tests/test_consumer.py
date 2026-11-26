from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase, override_settings

from exchange.services import ExchangeService
from resource_exchange.asgi import application


@override_settings(EXCHANGE_TELEMETRY_INTERVAL_MS=60000)
class ExchangeConsumerTests(TransactionTestCase):
    async def test_exchange_websocket_flow(self):
        communicator = WebsocketCommunicator(application, "/ws/exchange/")
        try:
            connected, _ = await communicator.connect()
            self.assertTrue(connected)

            hello = await communicator.receive_json_from(timeout=3)
            self.assertEqual(hello["type"], "connected")
            self.assertEqual(hello["service"], "Resource Exchange")

            await communicator.send_json_to(
                {"type": "start", "file_name": "test.xlsx", "total_rows": 2}
            )
            started = await communicator.receive_json_from(timeout=3)
            self.assertEqual(started["type"], "run_started")
            self.assertEqual(started["run"]["total_rows"], 2)

            await communicator.send_json_to(
                {
                    "type": "order",
                    "row": 1,
                    "order": {
                        "customer_code": "C-001",
                        "resource": "RICE",
                        "side": "SELL",
                        "quantity": 10,
                        "price": 100.0,
                        "timestamp": "2026-11-26T09:15:00+00:00",
                    },
                }
            )
            sell_ack = await communicator.receive_json_from(timeout=3)
            self.assertEqual(sell_ack["type"], "ack")
            self.assertEqual(sell_ack["trades"], [])
            self.assertEqual(sell_ack["order"]["status"], "PENDING")

            await communicator.send_json_to(
                {
                    "type": "order",
                    "row": 2,
                    "order": {
                        "customer_code": "C-002",
                        "resource": "RICE",
                        "side": "BUY",
                        "quantity": 10,
                        "price": 100.0,
                        "timestamp": "2026-11-26T09:15:01+00:00",
                    },
                }
            )
            buy_ack = await communicator.receive_json_from(timeout=3)
            self.assertEqual(buy_ack["type"], "ack")
            self.assertEqual(len(buy_ack["trades"]), 1)
            self.assertEqual(buy_ack["order"]["status"], "FILLED")
            self.assertEqual(buy_ack["book"]["book_orders"], 0)
            self.assertEqual(buy_ack["run"]["processed_rows"], 2)

            await communicator.send_json_to({"type": "finish"})
            finished = await communicator.receive_json_from(timeout=3)
            self.assertEqual(finished["type"], "run_finished")
            self.assertEqual(finished["run"]["status"], "COMPLETED")

            await communicator.send_json_to({"type": "reset"})
            reset = await communicator.receive_json_from(timeout=3)
            self.assertEqual(reset["type"], "reset")
            self.assertTrue(reset["ok"])
        finally:
            await communicator.disconnect()
            await database_sync_to_async(ExchangeService.get().reset)()
