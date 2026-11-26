from django.test import TestCase
from django.urls import reverse

from exchange.analytics import build_run_report
from exchange.services import ExchangeService


class LiveReportTests(TestCase):
    def setUp(self):
        self.service = ExchangeService()
        self.service.start_run("report-test.xlsx", total_rows=2)
        self.sell = self.service.submit_order(
            {
                "row": 1,
                "order": {
                    "customer_code": "C-001",
                    "resource": "RICE",
                    "side": "SELL",
                    "quantity": 5,
                    "price": 100.0,
                    "timestamp": "2026-11-26T09:15:00+00:00",
                },
            }
        )
        self.buy = self.service.submit_order(
            {
                "row": 2,
                "order": {
                    "customer_code": "C-002",
                    "resource": "RICE",
                    "side": "BUY",
                    "quantity": 5,
                    "price": 100.0,
                    "timestamp": "2026-11-26T09:15:01+00:00",
                },
            }
        )
        self.service.finish_run()
        self.run_id = self.service.active_run.pk

    def test_report_aggregates_run_and_process(self):
        report = build_run_report(self.run_id)
        self.assertEqual(report["mode"], "live")
        self.assertEqual(report["summary"]["orders"], 2)
        self.assertEqual(report["summary"]["trades"], 1)
        self.assertEqual(report["summary"]["volume"], 5)
        self.assertGreaterEqual(report["process"]["samples"], 1)
        self.assertEqual(len(report["series"]), report["process"]["samples"])
        self.assertEqual(report["resources"][0]["name"], "RICE")
        self.assertIn("match_ms_p95", report["matching"])

    def test_report_and_export_endpoints(self):
        report_response = self.client.get(
            reverse("run_report", args=[self.run_id])
        )
        self.assertEqual(report_response.status_code, 200)
        self.assertEqual(report_response.json()["summary"]["trades"], 1)

        trades_response = self.client.get(
            reverse("run_trades_export", args=[self.run_id])
        )
        self.assertEqual(trades_response.status_code, 200)
        self.assertIn("spreadsheetml", trades_response["Content-Type"])

        report_export = self.client.get(
            reverse("run_report_export", args=[self.run_id])
        )
        self.assertEqual(report_export.status_code, 200)
        self.assertIn("spreadsheetml", report_export["Content-Type"])
