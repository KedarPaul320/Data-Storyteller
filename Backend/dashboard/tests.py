import os
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings


SAMPLE_CSV = b"category,region,sales,units\nHardware,North,100,5\nSoftware,South,250,12\nHardware,South,400,20\nServices,North,150,8\n"


class DataStorytellerTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_media.cleanup)
        self.settings_override = override_settings(MEDIA_ROOT=self.temp_media.name)
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)
        self.client = Client()

    def _upload_sample_csv(self):
        upload = SimpleUploadedFile("sales.csv", SAMPLE_CSV, content_type="text/csv")
        return self.client.post("/api/upload/", {"file": upload})

    def test_landing_renders_and_dashboard_redirects_without_session(self):
        landing = self.client.get("/")
        self.assertEqual(landing.status_code, 200)
        self.assertContains(landing, "Data Storyteller")

        dashboard = self.client.get("/dashboard/")
        self.assertEqual(dashboard.status_code, 302)
        self.assertEqual(dashboard.url, "/")

    def test_upload_rejects_missing_or_invalid_files(self):
        missing = self.client.post("/api/upload/", {})
        self.assertEqual(missing.status_code, 400)

        bad_file = SimpleUploadedFile("notes.txt", b"hello", content_type="text/plain")
        rejected = self.client.post("/api/upload/", {"file": bad_file})
        self.assertEqual(rejected.status_code, 400)

    def test_upload_sets_session_and_renders_dashboard(self):
        res = self._upload_sample_csv()
        self.assertEqual(res.status_code, 201)
        payload = res.json()
        self.assertEqual(payload["original_name"], "sales.csv")
        self.assertEqual(payload["metadata"]["row_count"], 4)
        self.assertIn("sales", payload["metadata"]["numerical"])
        self.assertIn("category", payload["metadata"]["categorical"])

        dash = self.client.get("/dashboard/")
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "sales.csv")
        self.assertContains(dash, "Filtered Data")

    def test_analyze_applies_min_max_and_categorical_filters(self):
        upload_payload = self._upload_sample_csv().json()

        res = self.client.post(
            "/api/analyze/",
            {
                "file_id": upload_payload["file_id"],
                "filename": upload_payload["filename"],
                "filters": {
                    "category": ["Hardware", "Software"],
                    "sales": {"min": 150, "max": 350},
                },
            },
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["total_rows"], 4)
        self.assertEqual(body["filtered_rows"], 1)
        self.assertEqual(body["data"][0]["category"], "Software")
        self.assertEqual(body["summary_stats"]["sales"]["average"], 250.0)
        self.assertEqual(body["summary_stats"]["sales"]["median"], 250.0)
        self.assertEqual(body["summary_stats"]["sales"]["count"], 1)

    def test_generate_chart_succeeds_and_blocks_path_traversal(self):
        upload_payload = self._upload_sample_csv().json()

        chart_res = self.client.post(
            "/api/chart/generate/",
            {
                "file_id": upload_payload["file_id"],
                "filename": upload_payload["filename"],
                "filters": {"sales": {"min": 100, "max": 400}},
                "chart_type": "bar",
                "x_axis": "category",
                "y_axis": "sales",
            },
            content_type="application/json",
        )
        self.assertEqual(chart_res.status_code, 200)
        self.assertTrue(chart_res.json()["success"])
        self.assertIn("data", chart_res.json()["chart_data"])

        traversal_res = self.client.post(
            "/api/analyze/",
            {
                "file_id": "bad",
                "filename": "../db.sqlite3",
                "filters": {},
            },
            content_type="application/json",
        )
        self.assertEqual(traversal_res.status_code, 400)

    def test_clear_session_redirects_to_landing(self):
        self._upload_sample_csv()
        self.assertTrue(os.listdir(self.temp_media.name))
        res = self.client.post("/session/clear/")
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, "/")
        self.assertNotIn("file_session", self.client.session)
