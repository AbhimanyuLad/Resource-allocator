import json
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from exchange.lab.analysis import analyze_orders
from exchange.lab.generator import (
    generate_orders,
    parse_params,
    write_orders_workbook,
)
from exchange.lab.parser import LabParseError, parse_workbook


def params(order_count=150, seed=3):
    return parse_params(
        {
            "orders": order_count,
            "duration_seconds": 30,
            "seed": seed,
            "preset": "balanced",
            "resources": [
                {"name": "RICE", "base_price": 100},
                {"name": "STEEL", "base_price": 80},
            ],
        }
    )


class LabEngineTests(SimpleTestCase):
    def test_generator_is_reproducible_and_valid(self):
        first, meta = generate_orders(params())
        second, _ = generate_orders(params())
        self.assertEqual(
            [
                (o.timestamp, o.customer_code, o.resource, o.side, o.quantity, o.price)
                for o in first
            ],
            [
                (o.timestamp, o.customer_code, o.resource, o.side, o.quantity, o.price)
                for o in second
            ],
        )
        self.assertEqual(len(first), 150)
        self.assertEqual(meta["resources"], ["RICE", "STEEL"])
        self.assertEqual(first, sorted(first, key=lambda order: order.timestamp))
        for order in first:
            self.assertIn(order.side, {"BUY", "SELL"})
            self.assertGreater(order.quantity, 0)
            self.assertGreater(order.price, 0)
            self.assertIn(order.resource, {"RICE", "STEEL"})
            self.assertGreaterEqual(order.timestamp, params().start)
            self.assertLessEqual(
                order.timestamp,
                params().start + timedelta(seconds=30),
            )

    def test_analysis_produces_trades_market_and_events(self):
        orders, meta = generate_orders(params(250))
        recorded = []
        result = analyze_orders(
            orders,
            meta,
            bucket_count=60,
            price_bins=20,
            event_cb=lambda index, order, match: recorded.append(
                (index, order, match)
            ),
        )
        trades = result.pop("trades")
        self.assertEqual(result["summary"]["orders"], 250)
        self.assertGreater(result["summary"]["trades"], 0)
        self.assertEqual(set(result["market"]), {"RICE", "STEEL"})
        self.assertGreater(
            max(
                max(bucket["heat"])
                for market in result["market"].values()
                for bucket in market["buckets"]
            ),
            0,
        )
        self.assertTrue(result["latency_histogram"]["counts"])
        self.assertTrue(result["trade_sample"])
        self.assertEqual(len(orders), 250)
        self.assertEqual(len(recorded), 250)
        self.assertEqual(recorded[0][0], 1)
        self.assertEqual(len(trades), result["summary"]["trades"])

    def test_workbook_round_trips_through_server_parser(self):
        orders, meta = generate_orders(params(120))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "orders.xlsx"
            write_orders_workbook(path, orders, meta)
            parsed, parsed_meta = parse_workbook(path, max_orders=1000)
        self.assertEqual(len(parsed), 120)
        self.assertEqual(parsed_meta["resources"], ["RICE", "STEEL"])
        self.assertEqual(parsed[0].row_number, 2)

    def test_parser_rejects_missing_columns(self):
        import xlsxwriter

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.xlsx"
            workbook = xlsxwriter.Workbook(str(path))
            sheet = workbook.add_worksheet("Orders")
            sheet.write_row(0, 0, ["foo", "bar"])
            workbook.close()
            with self.assertRaises(LabParseError):
                parse_workbook(path, max_orders=100)

    def test_parser_accepts_common_header_aliases(self):
        import xlsxwriter

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "aliases.xlsx"
            workbook = xlsxwriter.Workbook(str(path))
            sheet = workbook.add_worksheet("Orders")
            sheet.write_row(
                0,
                0,
                ["Order Date", "Participant", "Product", "Order Side", "Qty", "Rate"],
            )
            sheet.write_row(1, 0, ["2026-12-05 09:15:00", "CUST-1", "Rice", "Buy", 10, 100])
            sheet.write_row(2, 0, ["2026-12-05 09:15:01", "CUST-2", "Rice", "Sell", 10, 100.5])
            workbook.close()
            orders, meta = parse_workbook(path, max_orders=100)
        self.assertEqual(len(orders), 2)
        self.assertEqual(orders[0].customer_code, "CUST-1")
        self.assertEqual(orders[0].resource, "RICE")
        self.assertEqual(orders[0].side, "BUY")
        self.assertEqual(meta["resources"], ["RICE"])

    def test_parser_rejects_overlong_identifiers(self):
        import xlsxwriter

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "long.xlsx"
            workbook = xlsxwriter.Workbook(str(path))
            sheet = workbook.add_worksheet("Orders")
            sheet.write_row(
                0,
                0,
                ["timestamp", "customer_code", "resource", "side", "quantity", "price"],
            )
            sheet.write_row(
                1,
                0,
                ["2026-12-05 09:15:00", "X" * 300, "RICE", "BUY", 10, 100],
            )
            workbook.close()
            with self.assertRaises(LabParseError) as raised:
                parse_workbook(path, max_orders=100)
        self.assertTrue(
            any("customer_code is longer" in error for error in raised.exception.errors)
        )


class ToolJobApiTests(TestCase):
    def _poll(self, job_id):
        for _ in range(80):
            response = self.client.get(reverse("tool_job_status", args=[job_id]))
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            if payload["status"] in {"done", "failed", "cancelled"}:
                return payload
            time.sleep(0.2)
        self.fail("Tool job did not finish in time")

    def test_generate_job_and_download(self):
        response = self.client.post(
            reverse("tool_job_create"),
            data=json.dumps(
                {
                    "orders": 150,
                    "duration_seconds": 20,
                    "seed": 5,
                    "preset": "balanced",
                    "resources": [
                        {"name": "RICE", "base_price": 100},
                        {"name": "STEEL", "base_price": 80},
                    ],
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        job_id = response.json()["job_id"]
        status = self._poll(job_id)
        self.assertEqual(status["status"], "done")
        self.assertEqual(status["stage"], "done")
        self.assertEqual(status["order_count"], 150)
        self.assertIn("orders", status["downloads"])

        export = self.client.get(status["downloads"]["orders"])
        self.assertEqual(export.status_code, 200)
        self.assertIn("spreadsheetml", export["Content-Type"])
