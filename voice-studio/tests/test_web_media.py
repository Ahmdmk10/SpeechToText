"""Unit test: Flask web routes untuk fitur Media."""

import io
import unittest

from web.app import app, db


class TestWebMedia(unittest.TestCase):
    def setUp(self) -> None:
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_dashboard_shows_media(self) -> None:
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Total Media", r.data)

    def test_media_page_render(self) -> None:
        r = self.client.get("/media")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Transkripsi Link YouTube", r.data)
        self.assertIn(b"Upload File", r.data)

    def test_upload_txt_file(self) -> None:
        data = {
            "file": (io.BytesIO(b"Materi Kuliah AI: Machine Learning"), "kuliah.txt")
        }
        r = self.client.post(
            "/media/file",
            data=data,
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"kuliah.txt", r.data)
        self.assertIn(b"Machine Learning", r.data)

    def test_export_txt_includes_media(self) -> None:
        r = self.client.get("/ekspor/txt")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"MEDIA (YOUTUBE & FILE)", r.data)


if __name__ == "__main__":
    unittest.main()
