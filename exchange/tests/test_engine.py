from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from library.engine import (
    BUY,
    SELL,
    STATUS_FILLED,
    STATUS_PARTIALLY_FILLED,
    STATUS_PENDING,
    ExchangeEngine,
    Order,
)

BASE = datetime(2026, 11, 26, 9, 15, tzinfo=timezone.utc)


class EngineTests(SimpleTestCase):
    def setUp(self):
        self.engine = ExchangeEngine()
        self.next_id = 1

    def order(
        self,
        side,
        quantity,
        price,
        resource="RICE",
        seconds=0,
        customer="C1",
        order_id=None,
    ):
        if order_id is None:
            order_id = self.next_id
            self.next_id += 1
        return Order(
            order_id=order_id,
            customer_code=customer,
            resource=resource,
            side=side,
            quantity=quantity,
            price=price,
            timestamp=BASE + timedelta(seconds=seconds),
        )

    def submit(self, *args, **kwargs):
        return self.engine.submit(self.order(*args, **kwargs))

    # -- matching --------------------------------------------------------
    def test_crossing_orders_match_at_midpoint(self):
        sell = self.submit(SELL, 10, 100.00)
        self.assertEqual(sell.fills, [])
        self.assertEqual(sell.status, STATUS_PENDING)

        buy = self.submit(BUY, 10, 100.50, seconds=1)
        self.assertEqual(len(buy.fills), 1)
        fill = buy.fills[0]
        self.assertEqual(fill.quantity, 10)
        self.assertEqual(fill.price, 100.25)
        self.assertEqual(fill.sell_order_id, sell.order.order_id)
        self.assertEqual(buy.status, STATUS_FILLED)
        self.assertEqual(buy.snapshot.book_orders, 0)

    def test_lowest_ask_matches_first(self):
        high = self.submit(SELL, 10, 100.50)
        low = self.submit(SELL, 10, 100.00)

        buy = self.submit(BUY, 15, 101.00)
        self.assertEqual([fill.sell_order_id for fill in buy.fills], [
            low.order.order_id,
            high.order.order_id,
        ])
        self.assertEqual([fill.quantity for fill in buy.fills], [10, 5])
        self.assertEqual([fill.price for fill in buy.fills], [100.50, 100.75])

    def test_highest_bid_matches_first(self):
        low = self.submit(BUY, 5, 100.00)
        high = self.submit(BUY, 5, 101.00)

        sell = self.submit(SELL, 5, 100.00)
        self.assertEqual(sell.fills[0].buy_order_id, high.order.order_id)
        self.assertEqual(sell.fills[0].price, 100.50)
        self.assertEqual(low.status, STATUS_PENDING)

    def test_earlier_timestamp_wins_at_equal_price(self):
        later = self.submit(SELL, 5, 100.00, seconds=10)
        earlier = self.submit(SELL, 5, 100.00, seconds=0)

        buy = self.submit(BUY, 5, 100.00, seconds=20)
        self.assertEqual(buy.fills[0].sell_order_id, earlier.order.order_id)
        self.assertEqual(later.status, STATUS_PENDING)

    def test_arrival_sequence_breaks_timestamp_ties(self):
        first = self.submit(SELL, 5, 100.00)
        second = self.submit(SELL, 5, 100.00)

        buy = self.submit(BUY, 5, 100.00)
        self.assertEqual(buy.fills[0].sell_order_id, first.order.order_id)
        self.assertEqual(second.status, STATUS_PENDING)

    def test_one_buy_consumes_multiple_sells(self):
        self.submit(SELL, 3, 100.00)
        self.submit(SELL, 4, 101.00)

        buy = self.submit(BUY, 9, 102.00)
        self.assertEqual(len(buy.fills), 2)
        self.assertEqual([fill.quantity for fill in buy.fills], [3, 4])
        self.assertEqual(buy.status, STATUS_PARTIALLY_FILLED)
        self.assertEqual(buy.order.remaining, 2)
        self.assertEqual(buy.snapshot.best_bid, 102.00)
        self.assertIsNone(buy.snapshot.best_ask)

    def test_partial_fill_rests_the_remainder(self):
        sell = self.submit(SELL, 5, 100.00)
        buy = self.submit(BUY, 12, 100.00)

        self.assertEqual(len(buy.fills), 1)
        self.assertEqual(buy.status, STATUS_PARTIALLY_FILLED)
        self.assertEqual(buy.order.remaining, 7)
        self.assertEqual(buy.snapshot.asks, [])
        self.assertEqual(buy.snapshot.best_bid, 100.00)
        self.assertEqual(buy.snapshot.bids[0].quantity, 7)

    def test_no_cross_leaves_both_sides_resting(self):
        buy = self.submit(BUY, 5, 99.00)
        sell = self.submit(SELL, 5, 100.00)

        self.assertEqual(buy.fills, [])
        self.assertEqual(sell.fills, [])
        snapshot = sell.snapshot
        self.assertEqual(snapshot.best_bid, 99.00)
        self.assertEqual(snapshot.best_ask, 100.00)
        self.assertEqual(snapshot.spread, 1.00)

    def test_midpoint_rounds_half_up(self):
        self.submit(SELL, 1, 100.00)
        buy = self.submit(BUY, 1, 100.01)
        self.assertEqual(buy.fills[0].price, 100.01)

    # -- per-resource isolation -----------------------------------------
    def test_books_are_isolated_per_resource(self):
        steel_sell = self.submit(SELL, 5, 100.00, resource="STEEL")
        rice_buy = self.submit(BUY, 5, 100.00, resource="RICE")

        self.assertEqual(rice_buy.fills, [])
        self.assertEqual(steel_sell.status, STATUS_PENDING)
        self.assertEqual(self.engine.snapshot("STEEL").best_ask, 100.00)
        self.assertEqual(self.engine.snapshot("RICE").best_bid, 100.00)

        steel_buy = self.submit(BUY, 5, 100.00, resource="STEEL")
        self.assertEqual(len(steel_buy.fills), 1)
        self.assertEqual(
            steel_buy.fills[0].sell_order_id, steel_sell.order.order_id
        )

    def test_top_of_one_book_does_not_block_another(self):
        rice_buy = self.submit(BUY, 5, 100.00, resource="RICE")
        self.submit(BUY, 5, 200.00, resource="STEEL")

        rice_sell = self.submit(SELL, 5, 100.00, resource="RICE")
        self.assertEqual(len(rice_sell.fills), 1)
        self.assertEqual(
            rice_sell.fills[0].buy_order_id, rice_buy.order.order_id
        )

    # -- heaps, stats, reset --------------------------------------------
    def test_heap_view_root_is_best_price(self):
        self.submit(BUY, 1, 100.00)
        self.submit(BUY, 1, 105.00)
        self.submit(BUY, 1, 101.00)
        self.submit(SELL, 1, 111.00)
        self.submit(SELL, 1, 109.00)
        self.submit(SELL, 1, 110.00)

        bid_root = self.engine.heap_view("RICE", BUY, 10)[0]
        ask_root = self.engine.heap_view("RICE", SELL, 10)[0]
        self.assertEqual(bid_root.price, 105.00)
        self.assertEqual(ask_root.price, 109.00)

    def test_stats_are_reported(self):
        self.submit(SELL, 5, 100.00)
        buy = self.submit(BUY, 5, 100.00)
        self.assertGreaterEqual(buy.stats.iterations, 1)
        self.assertGreaterEqual(buy.stats.pops, 1)
        self.assertGreaterEqual(buy.stats.elapsed_ms, 0.0)
        self.assertEqual(buy.stats.book_orders, 0)

    def test_reset_clears_every_book(self):
        self.submit(BUY, 5, 100.00, resource="RICE")
        self.submit(SELL, 5, 100.00, resource="STEEL")
        self.assertEqual(self.engine.book_orders, 2)

        self.engine.reset()
        self.assertEqual(self.engine.book_orders, 0)
        self.assertEqual(self.engine.snapshot("RICE").bids, [])
        self.assertEqual(self.engine.snapshot("STEEL").asks, [])

    # -- validation ------------------------------------------------------
    def test_invalid_orders_are_rejected(self):
        with self.assertRaises(ValueError):
            self.order(SELL, 0, 100.00)
        with self.assertRaises(ValueError):
            self.order(SELL, 5, 0)
        with self.assertRaises(ValueError):
            self.order("HOLD", 5, 100.00)
        with self.assertRaises(ValueError):
            self.order(SELL, 5, 100.00, resource="")

    def test_integral_float_quantity_is_accepted(self):
        order = self.order(SELL, 5.0, 100.0)
        self.assertEqual(order.quantity, 5)
        self.assertEqual(order.remaining, 5)
