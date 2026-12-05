from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase

from exchange.models import Session
from resource_exchange.asgi import application


class SessionProgressSocketTests(TransactionTestCase):
    async def test_socket_pushes_processing_then_ready(self):
        session = await database_sync_to_async(Session.objects.create)(
            file_name="orders.xlsx",
            status=Session.STATUS_PROCESSING,
            stage="reading",
            progress=10,
            message="Reading the workbook…",
        )
        communicator = WebsocketCommunicator(
            application, f"/ws/sessions/{session.pk}/"
        )
        try:
            connected, _ = await communicator.connect(timeout=3)
            self.assertTrue(connected)

            first = await communicator.receive_json_from(timeout=3)
            self.assertEqual(first["type"], "session_progress")
            self.assertEqual(first["status"], "PROCESSING")
            self.assertEqual(first["progress"], 10)

            await database_sync_to_async(
                Session.objects.filter(pk=session.pk).update
            )(
                status=Session.STATUS_READY,
                stage="ready",
                progress=100,
                message="Ready",
                order_count=100,
                trade_count=80,
            )

            final = await communicator.receive_json_from(timeout=4)
            self.assertEqual(final["type"], "session_progress")
            self.assertEqual(final["status"], "READY")
            self.assertEqual(final["progress"], 100)
        finally:
            await communicator.disconnect()
