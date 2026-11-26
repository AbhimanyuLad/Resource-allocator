from django.test import TestCase

from exchange.models import Order, Run, Trade
from exchange.services import ExchangeService


class ExchangeServiceTests(TestCase):
    def setUp(self):
        self.service = ExchangeService()
        self.service.start_run("orders.xlsx", total_rows=2)

    def submit(
        self,
        row,
        side,
        quantity,
        price,
        resource="RICE",
        customer="C-001",
        timestamp="2026-11-26T09:15:00+00:00",
    ):
        return self.service.submit_order(
            {
                "type": "order",
                "row": row,
                "order": {
                    "customer_code": customer,
                    "resource": resource,
                    "side": side,
                    "quantity": quantity,
                    "price": price,
                    "timestamp": timestamp,
                },
            }
        )

    def test_order_and_trade_state_is_persisted(self):
        sell_ack = self.submit(1, "SELL", 10, 100.00)
        self.assertEqual(sell_ack["type"], "ack")
        self.assertEqual(sell_ack["trades"], [])
        self.assertEqual(sell_ack["order"]["status"], Order.STATUS_PENDING)
        self.assertEqual(sell_ack["order"]["remaining_quantity"], 10)

        buy_ack = self.submit(
            2,
            "BUY",
            10,
            100.00,
            timestamp="2026-11-26T09:15:01+00:00",
        )
        self.assertEqual(len(buy_ack["trades"]), 1)
        self.assertEqual(buy_ack["trades"][0]["quantity"], 10)
        self.assertEqual(buy_ack["trades"][0]["price"], 100.00)
        self.assertEqual(buy_ack["order"]["status"], Order.STATUS_FILLED)

        buy = Order.objects.get(pk=buy_ack["order"]["id"])
        sell = Order.objects.get(pk=sell_ack["order"]["id"])
        self.assertEqual(buy.status, Order.STATUS_FILLED)
        self.assertEqual(buy.executed_quantity, 10)
        self.assertEqual(buy.remaining_quantity, 0)
        self.assertEqual(sell.status, Order.STATUS_FILLED)
        self.assertEqual(Trade.objects.count(), 1)

        trade = Trade.objects.get()
        self.assertEqual(trade.buy_order_id, buy.pk)
        self.assertEqual(trade.sell_order_id, sell.pk)
        self.assertEqual(float(trade.transaction_amount), 1000.00)

        run = Run.objects.get(pk=self.service.active_run.pk)
        self.assertEqual(run.processed_rows, 2)

    def test_partial_fill_is_persisted(self):
        sell_ack = self.submit(1, "SELL", 5, 100.00)
        buy_ack = self.submit(
            2,
            "BUY",
            10,
            100.00,
            timestamp="2026-11-26T09:15:01+00:00",
        )

        buy = Order.objects.get(pk=buy_ack["order"]["id"])
        sell = Order.objects.get(pk=sell_ack["order"]["id"])
        self.assertEqual(buy.status, Order.STATUS_PARTIALLY_FILLED)
        self.assertEqual(buy.executed_quantity, 5)
        self.assertEqual(buy.remaining_quantity, 5)
        self.assertEqual(sell.status, Order.STATUS_FILLED)

    def test_resources_are_isolated(self):
        self.submit(1, "SELL", 5, 100.00, resource="STEEL")
        ack = self.submit(2, "BUY", 5, 100.00, resource="RICE")
        self.assertEqual(ack["trades"], [])
        self.assertEqual(ack["book"]["resource"], "RICE")

    def test_invalid_order_does_not_create_a_row(self):
        with self.assertRaises(ValueError):
            self.submit(1, "HOLD", 5, 100.00)
        self.assertEqual(Order.objects.count(), 0)

    def test_finish_run_marks_it_completed(self):
        self.submit(1, "BUY", 5, 100.00)
        payload = self.service.finish_run()
        self.assertEqual(payload["run"]["status"], Run.STATUS_COMPLETED)
        self.assertEqual(
            Run.objects.get(pk=self.service.active_run.pk).status,
            Run.STATUS_COMPLETED,
        )

    def test_reset_clears_books_and_active_run(self):
        self.submit(1, "BUY", 5, 100.00)
        self.service.reset()
        self.assertEqual(self.service.engine.book_orders, 0)
        self.assertIsNone(self.service.active_run)

    def test_new_run_starts_with_empty_books(self):
        self.submit(1, "BUY", 5, 100.00)
        self.service.start_run("second.xlsx", total_rows=1)
        self.assertEqual(self.service.engine.book_orders, 0)

    def test_orders_require_an_active_run(self):
        self.service.reset()
        with self.assertRaises(ValueError):
            self.submit(1, "BUY", 5, 100.00)
