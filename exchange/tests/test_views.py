from django.test import TestCase
from django.urls import reverse

from exchange.models import Session


class SiteViewTests(TestCase):
    def test_home_renders(self):
        response = self.client.get(reverse("home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Replay a market")
        self.assertContains(response, "Browse sessions")

    def test_sessions_page_renders_uploader(self):
        response = self.client.get(reverse("sessions"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "New session")
        self.assertContains(response, "Drop an .xlsx workbook")

    def test_sessions_page_hides_legacy_runs(self):
        Session.objects.create(
            file_name="old.xlsx",
            status=Session.STATUS_FAILED,
            stage="legacy",
            message="Legacy run",
        )
        response = self.client.get(reverse("sessions"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "old.xlsx")

    def test_session_detail_renders_player(self):
        session = Session.objects.create(
            name="Test session",
            file_name="orders.xlsx",
            status=Session.STATUS_READY,
            stage="ready",
            progress=100,
            order_count=120,
            trade_count=109,
            resource_count=2,
            duration_seconds=30,
        )
        response = self.client.get(reverse("session_detail", args=[session.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertContains(response, "Test session")
        self.assertContains(response, "replayPlayBtn")
        self.assertContains(response, "sessionKpis")

    def test_tool_renders_generator(self):
        response = self.client.get(reverse("tool"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Generate &amp; open session")
        self.assertContains(response, "toolPreset")

    def test_about_renders_report_and_author(self):
        response = self.client.get(reverse("about"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The heap")
        self.assertContains(response, "Abhimanyu Lad")
        self.assertContains(response, "https://www.linkedin.com/in/abhimanyu-lad/")

    def test_health_endpoint(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["app"], "Resource Exchange")
