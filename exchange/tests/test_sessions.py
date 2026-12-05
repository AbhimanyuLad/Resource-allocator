import json
import tempfile
import time
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from exchange import sessions
from exchange.lab import jobs
from exchange.lab.generator import (
    generate_orders,
    parse_params,
    write_orders_workbook,
)
from exchange.models import Order, Session, Trade


def build_workbook(directory: Path, *, orders: int = 120, seed: int = 11) -> Path:
    params = parse_params(
        {
            "orders": orders,
            "duration_seconds": 30,
            "seed": seed,
            "preset": "balanced",
            "resources": [
                {"name": "RICE", "base_price": 100},
                {"name": "STEEL", "base_price": 80},
            ],
        }
    )
    order_rows, meta = generate_orders(params)
    path = directory / f"orders-{orders}-{seed}.xlsx"
    write_orders_workbook(path, order_rows, meta)
    return path


@override_settings(EXCHANGE_SESSION_SYNC=True)
class SessionPipelineTests(TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.session_root = Path(self.tempdir.name) / "sessions"
        self.override = override_settings(EXCHANGE_SESSION_DIR=self.session_root)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.workbook = build_workbook(Path(self.tempdir.name))

    def test_pipeline_writes_timeline_rows_and_analysis(self):
        session = sessions.create_session_from_path(
            self.workbook, file_name="orders.xlsx"
        )
        session.refresh_from_db()

        self.assertEqual(session.status, Session.STATUS_READY)
        self.assertEqual(session.order_count, 120)
        self.assertGreater(session.trade_count, 0)
        self.assertEqual(session.resource_count, 2)
        self.assertEqual(session.progress, 100)
        self.assertTrue(self.workbook.exists())
        self.assertTrue(sessions.source_path(session).exists())
        self.assertTrue(sessions.timeline_path(session).exists())
        self.assertTrue(sessions.analysis_path(session).exists())

        lines = (
            sessions.timeline_path(session)
            .read_text(encoding="utf-8")
            .splitlines()
        )
        header = json.loads(lines[0])
        self.assertEqual(header["type"], "session")
        self.assertEqual(header["version"], 1)
        self.assertEqual(header["order_count"], 120)
        self.assertEqual(len(header["resources"]), 2)
        self.assertEqual(len(lines), 121)

        event = json.loads(lines[1])
        self.assertEqual(len(event), 9)
        self.assertIsInstance(event[8], list)

        analysis = json.loads(
            sessions.analysis_path(session).read_text(encoding="utf-8")
        )
        self.assertEqual(analysis["mode"], "session")
        self.assertEqual(analysis["summary"]["orders"], 120)
        self.assertIn("market", analysis)
        self.assertIn("report", analysis)
        self.assertEqual(analysis["report"]["mode"], "session")

        self.assertEqual(Order.objects.filter(session=session).count(), 120)
        self.assertEqual(
            Trade.objects.filter(session=session).count(), session.trade_count
        )
        self.assertTrue(session.samples.exists())

        status = self.client.get(reverse("session_status", args=[session.pk]))
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["status"], "READY")

        timeline = self.client.get(reverse("session_timeline", args=[session.pk]))
        self.assertEqual(timeline.status_code, 200)
        self.assertEqual(timeline["Content-Type"], "application/x-ndjson")
        self.assertIn("no-store", timeline["Cache-Control"])
        # Consume the stream so the file handle is released. Calling
        # response.close() in a TestCase sends request_finished and closes the
        # shared test connection, which breaks the surrounding transaction.
        self.assertGreater(len(b"".join(timeline.streaming_content)), 0)

        analysis_response = self.client.get(
            reverse("session_analysis", args=[session.pk])
        )
        self.assertEqual(analysis_response.status_code, 200)
        self.assertEqual(analysis_response.json()["summary"]["orders"], 120)

        trade_export = self.client.get(
            reverse("session_trades_export", args=[session.pk])
        )
        self.assertEqual(trade_export.status_code, 200)
        self.assertIn("spreadsheetml", trade_export["Content-Type"])
        b"".join(trade_export.streaming_content)

        report_export = self.client.get(
            reverse("session_report_xport", args=[session.pk])
        )
        self.assertEqual(report_export.status_code, 200)
        self.assertIn("spreadsheetml", report_export["Content-Type"])
        b"".join(report_export.streaming_content)

    def test_upload_api_processes_synchronously_for_tests(self):
        uploaded = SimpleUploadedFile(
            "orders.xlsx",
            self.workbook.read_bytes(),
            content_type=(
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        )
        response = self.client.post(
            reverse("session_create"),
            data={
                "file": uploaded,
                "name": "API session",
                "default_resource": "DEFAULT",
            },
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["status"], "READY")
        self.assertEqual(payload["name"], "API session")

        session = Session.objects.get(pk=payload["id"])
        self.assertEqual(session.source_kind, "upload")
        self.assertEqual(session.order_count, 120)

    def test_generated_job_can_become_a_session(self):
        payload = jobs.create_generate_job(
            {
                "orders": 80,
                "duration_seconds": 15,
                "seed": 4,
                "preset": "balanced",
                "resources": [{"name": "RICE", "base_price": 100}],
            }
        )
        for _ in range(120):
            job = jobs.get_job(payload.id)
            if job.status in {"done", "failed", "cancelled"}:
                break
            time.sleep(0.1)
        self.assertEqual(job.status, "done")

        response = self.client.post(
            reverse("session_from_job"),
            data=json.dumps({"job_id": payload.id}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        result = response.json()
        self.assertEqual(result["status"], "READY")
        session = Session.objects.get(pk=result["id"])
        self.assertEqual(session.source_kind, "generated")
        self.assertEqual(session.order_count, 80)

    def test_long_customer_codes_are_supported(self):
        import xlsxwriter

        customer = "CUSTOMER-" + "X" * 90
        path = Path(self.tempdir.name) / "long-customer.xlsx"
        workbook = xlsxwriter.Workbook(str(path))
        sheet = workbook.add_worksheet("Orders")
        sheet.write_row(
            0,
            0,
            ["timestamp", "customer_code", "resource", "side", "quantity", "price"],
        )
        sheet.write_row(1, 0, ["2026-12-05 09:15:00", customer, "RICE", "SELL", 10, 100])
        sheet.write_row(2, 0, ["2026-12-05 09:15:01", customer, "RICE", "BUY", 10, 100])
        workbook.close()

        session = sessions.create_session_from_path(
            path, file_name="long-customer.xlsx"
        )
        session.refresh_from_db()
        self.assertEqual(session.status, Session.STATUS_READY)
        self.assertEqual(
            Order.objects.filter(session=session, customer_code=customer).count(), 2
        )

    def test_invalid_workbook_marks_session_failed(self):
        import xlsxwriter

        bad_path = Path(self.tempdir.name) / "bad.xlsx"
        workbook = xlsxwriter.Workbook(str(bad_path))
        sheet = workbook.add_worksheet("Orders")
        sheet.write_row(0, 0, ["foo", "bar"])
        workbook.close()

        session = sessions.create_session_from_path(
            bad_path, file_name="bad.xlsx"
        )
        session.refresh_from_db()
        self.assertEqual(session.status, Session.STATUS_FAILED)
        self.assertTrue(session.error)
        self.assertTrue(session.error_details)
        self.assertFalse(sessions.timeline_path(session).exists())
