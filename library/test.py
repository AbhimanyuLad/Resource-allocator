
import datetime
import heapq
import unittest

from Exchange import Exchange


# --------------------------------------------------
# ORDER CREATION
# --------------------------------------------------

BASE_TIME = datetime.datetime(2026, 11, 24, 10, 0, 0)


def make_order(price, order_id, user_id, resource_id,
               quantity, order_type, seconds=0):

    timestamp = BASE_TIME + datetime.timedelta(seconds=seconds)

    return (
        price,
        timestamp,
        order_id,
        user_id,
        resource_id,
        quantity,
        order_type
    )


def run_orders(orders):
    """Run one independent test with fresh heaps."""

    buy_heap = []
    sell_heap = []
    all_trades = []

    for order in orders:
        trades = Exchange.exchange(order, buy_heap, sell_heap)
        all_trades.extend(trades)

    return all_trades, buy_heap, sell_heap


def remaining_orders(heap):
    """Return {order_id: remaining_quantity}."""

    return {
        order[2]: order[5]
        for order in heap
    }


# --------------------------------------------------
# TEST CASES
# --------------------------------------------------

class TestExchange(unittest.TestCase):

    # 1. Exact price matching
    def test_01_exact_price(self):
        trades, buys, sells = run_orders([
            make_order(100, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0][3], 5)
        self.assertEqual(buys, [])
        self.assertEqual(sells, [])

    # 2. BUY price higher than SELL
    def test_02_buy_higher_price(self):
        trades, buys, sells = run_orders([
            make_order(150, 101, 1, 10, 10, 1),
            make_order(120, 102, 2, 10, 10, 0)
        ])

        self.assertEqual(trades[0][3], 10)
        self.assertEqual(buys, [])
        self.assertEqual(sells, [])

    # 3. BUY price lower than SELL
    def test_03_buy_lower_price(self):
        trades, buys, sells = run_orders([
            make_order(90, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 0)
        self.assertEqual(remaining_orders(buys), {101: 5})
        self.assertEqual(remaining_orders(sells), {102: 5})

    # 4. Partial BUY fill
    def test_04_partial_buy(self):
        trades, buys, sells = run_orders([
            make_order(150, 101, 1, 10, 10, 1),
            make_order(100, 102, 2, 10, 4, 0)
        ])

        self.assertEqual(trades[0][3], 4)
        self.assertEqual(remaining_orders(buys), {101: 6})

    # 5. Partial SELL fill
    def test_05_partial_sell(self):
        trades, buys, sells = run_orders([
            make_order(150, 101, 1, 10, 4, 1),
            make_order(100, 102, 2, 10, 10, 0)
        ])

        self.assertEqual(trades[0][3], 4)
        self.assertEqual(remaining_orders(sells), {102: 6})

    # 6. Equal quantities
    def test_06_equal_quantities(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 8, 1),
            make_order(110, 102, 2, 10, 8, 0)
        ])

        self.assertEqual(trades[0][3], 8)
        self.assertEqual(buys, [])
        self.assertEqual(sells, [])

    # 7. One BUY matches multiple SELL orders
    def test_07_one_buy_multiple_sells(self):
        trades, buys, sells = run_orders([
            make_order(150, 101, 1, 10, 10, 1),
            make_order(100, 102, 2, 10, 3, 0),
            make_order(110, 103, 3, 10, 4, 0)
        ])

        self.assertEqual(len(trades), 2)
        self.assertEqual(
            sum(trade[3] for trade in trades), 7
        )
        self.assertEqual(remaining_orders(buys), {101: 3})

    # 8. One SELL matches multiple BUY orders
    def test_08_one_sell_multiple_buys(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 3, 1),
            make_order(110, 102, 2, 10, 4, 1),
            make_order(100, 103, 3, 10, 6, 0)
        ])

        self.assertEqual(len(trades), 2)
        self.assertEqual(
            [(t[1], t[3]) for t in trades],
            [(101, 3), (102, 3)]
        )
        self.assertEqual(remaining_orders(buys), {102: 1})

    # 9. Multiple BUY and SELL orders
    def test_09_multiple_orders(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 10, 1),
            make_order(110, 102, 2, 10, 8, 1),
            make_order(100, 103, 3, 10, 6, 0),
            make_order(105, 104, 4, 10, 7, 0)
        ])

        self.assertEqual(len(trades), 3)
        self.assertEqual(remaining_orders(buys), {102: 5})
        self.assertEqual(sells, [])

    # 10. Partial match followed by another BUY
    def test_10_partial_then_next_buy(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1),
            make_order(110, 102, 2, 10, 5, 1),
            make_order(100, 103, 3, 10, 8, 0)
        ])

        self.assertEqual(len(trades), 2)
        self.assertEqual(remaining_orders(buys), {102: 2})

    # 11. No matching order
    def test_11_no_match(self):
        trades, buys, sells = run_orders([
            make_order(90, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 0)
        self.assertEqual(len(buys), 1)
        self.assertEqual(len(sells), 1)

    # 12. Highest BUY price gets priority
    def test_12_highest_buy_priority(self):
        trades, buys, sells = run_orders([
            make_order(100, 101, 1, 10, 5, 1),
            make_order(120, 102, 2, 10, 5, 1),
            make_order(90, 103, 3, 10, 5, 0)
        ])

        self.assertEqual(trades[0][1], 102)

    # 13. Lowest SELL price gets priority
    def test_13_lowest_sell_priority(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 0),
            make_order(100, 102, 2, 10, 5, 0),
            make_order(130, 103, 3, 10, 5, 1)
        ])

        self.assertEqual(trades[0][2], 102)

    # 14. Older BUY gets priority at equal price
    def test_14_buy_time_priority(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1, 0),
            make_order(120, 102, 2, 10, 5, 1, 10),
            make_order(100, 103, 3, 10, 5, 0, 20)
        ])

        self.assertEqual(trades[0][1], 101)

    # 15. Older SELL gets priority at equal price
    def test_15_sell_time_priority(self):
        trades, buys, sells = run_orders([
            make_order(100, 101, 1, 10, 5, 0, 0),
            make_order(100, 102, 2, 10, 5, 0, 10),
            make_order(120, 103, 3, 10, 5, 1, 20)
        ])

        self.assertEqual(trades[0][2], 101)

    # 16. Same timestamp: order ID breaks tie
    def test_16_same_timestamp(self):
        trades, buys, sells = run_orders([
            make_order(120, 102, 1, 10, 5, 1, 0),
            make_order(120, 101, 2, 10, 5, 1, 0),
            make_order(100, 103, 3, 10, 5, 0, 10)
        ])

        self.assertEqual(trades[0][1], 101)

    # 17. Same resource ID
    def test_17_same_resource(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 1)

    # 18. Different resource IDs
    def test_18_different_resources(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 20, 5, 0)
        ])

        self.assertEqual(len(trades), 0)

    # 19. Reverse different resource IDs
    def test_19_reverse_resources(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 20, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 0)

    # 20. Same resource, partial match
    def test_20_same_resource_partial(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 10, 1),
            make_order(100, 102, 2, 10, 3, 0)
        ])

        self.assertEqual(trades[0][3], 3)
        self.assertEqual(remaining_orders(buys), {101: 7})

    # 21-25. Quantity validation
    # These tests expect ValueError.
    # They will FAIL until you implement input validation.

    def test_21_zero_buy_quantity(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(120, 101, 1, 10, 0, 1)])

    def test_22_zero_sell_quantity(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(100, 102, 2, 10, 0, 0)])

    def test_23_negative_buy_quantity(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(120, 101, 1, 10, -5, 1)])

    def test_24_negative_sell_quantity(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(100, 102, 2, 10, -5, 0)])

    def test_25_quantity_one(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 1, 1),
            make_order(100, 102, 2, 10, 1, 0)
        ])

        self.assertEqual(trades[0][3], 1)

    # 26-30. Price validation and large prices
    # These validation tests expect ValueError.

    def test_26_zero_buy_price(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(0, 101, 1, 10, 5, 1)])

    def test_27_zero_sell_price(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(0, 102, 2, 10, 5, 0)])

    def test_28_negative_buy_price(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(-100, 101, 1, 10, 5, 1)])

    def test_29_negative_sell_price(self):
        with self.assertRaises(ValueError):
            run_orders([make_order(-100, 102, 2, 10, 5, 0)])

    def test_30_large_prices(self):
        trades, buys, sells = run_orders([
            make_order(1000000, 101, 1, 10, 5, 1),
            make_order(999999, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(trades[0][3], 5)

    # 31. Automatic order ID
    def test_31_automatic_id(self):
        trades, buys, sells = run_orders([
            make_order(120, None, 1, 10, 5, 1)
        ])

        self.assertIsNotNone(buy_heap_id := buys[0][2])

    # 32. Existing order ID should be preserved
    def test_32_existing_id(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1)
        ])

        self.assertEqual(buys[0][2], 101)

    # 33. Duplicate order IDs
    # This test expects ValueError after duplicate-ID validation is added.
    def test_33_duplicate_id(self):
        with self.assertRaises(ValueError):
            run_orders([
                make_order(120, 101, 1, 10, 5, 1),
                make_order(110, 101, 2, 10, 5, 1)
            ])

    # 34. Earlier timestamp gets priority
    def test_34_different_timestamps(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1, 0),
            make_order(120, 102, 2, 10, 5, 1, 10),
            make_order(100, 103, 3, 10, 5, 0, 20)
        ])

        self.assertEqual(trades[0][1], 101)

    # 35. Identical timestamps
    def test_35_identical_timestamps(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1, 0),
            make_order(120, 102, 2, 10, 5, 1, 0),
            make_order(100, 103, 3, 10, 5, 0, 10)
        ])

        self.assertEqual(trades[0][1], 101)

    # 36. Multiple resources
    # This test exposes the single-heap resource-priority problem.
    def test_36_multiple_resources(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1),
            make_order(130, 102, 2, 20, 5, 1),
            make_order(100, 103, 3, 10, 5, 0)
        ])

        self.assertTrue(
            any(t[1] == 101 and t[2] == 103 for t in trades)
        )

    # 37. Several incoming orders
    def test_37_several_incoming_orders(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 10, 1),
            make_order(130, 102, 2, 10, 5, 1),
            make_order(100, 103, 3, 10, 4, 0),
            make_order(110, 104, 4, 10, 6, 0),
            make_order(140, 105, 5, 10, 3, 1)
        ])

        self.assertEqual(
            sum(t[3] for t in trades), 13
        )

    # 38. Fully fulfilled incoming order
    def test_38_fully_fulfilled(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 5, 1),
            make_order(100, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(buys, [])
        self.assertEqual(sells, [])

    # 39. Partially fulfilled incoming order
    def test_39_partially_fulfilled(self):
        trades, buys, sells = run_orders([
            make_order(120, 101, 1, 10, 10, 1),
            make_order(100, 102, 2, 10, 4, 0)
        ])

        self.assertEqual(remaining_orders(buys), {101: 6})

    # 40. No matching order
    def test_40_no_matching_order(self):
        trades, buys, sells = run_orders([
            make_order(90, 101, 1, 10, 5, 1),
            make_order(120, 102, 2, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 0)
        self.assertEqual(len(buys), 1)
        self.assertEqual(len(sells), 1)

    # 41. Repeated partial matches
    def test_41_repeated_partial_matches(self):
        trades, buys, sells = run_orders([
            make_order(150, 101, 1, 10, 4, 1),
            make_order(140, 102, 2, 10, 6, 1),
            make_order(100, 103, 3, 10, 3, 0),
            make_order(110, 104, 4, 10, 4, 0),
            make_order(120, 105, 5, 10, 5, 0)
        ])

        self.assertEqual(len(trades), 4)
        self.assertEqual(sum(t[3] for t in trades), 12)
        self.assertEqual(buys, [])
        self.assertEqual(sells, [])

    # 42. Heap root removal
    def test_42_heap_root_removal(self):
        trades, buys, sells = run_orders([
            make_order(100, 101, 1, 10, 5, 0),
            make_order(110, 102, 2, 10, 5, 0),
            make_order(120, 103, 3, 10, 5, 0),
            make_order(130, 104, 4, 10, 5, 1)
        ])

        self.assertEqual(trades[0][2], 101)
        self.assertEqual(
            remaining_orders(sells),
            {102: 5, 103: 5}
        )


# --------------------------------------------------
# RUN ALL TESTS
# --------------------------------------------------

if __name__ == "__main__":
    unittest.main(verbosity=2)
