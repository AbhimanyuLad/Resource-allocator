from django.test import TestCase
from django.urls import reverse


class DashboardViewTests(TestCase):
    def test_dashboard_renders(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Resource Exchange")
        self.assertContains(response, "Generate &amp; analyze")

    def test_data_lab_view_renders(self):
        response = self.client.get(reverse("dashboard"), {"view": "lab"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Data Lab")
        self.assertContains(response, "Market map")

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
