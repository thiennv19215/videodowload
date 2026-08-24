import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main


class ApiContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.fake_result = {
            "video_id": "demo-1",
            "webpage_url": "https://www.tiktok.com/@creator/video/123",
            "title": "Sample Video",
            "caption": "",
            "description": "",
            "content": "",
            "hashtags": [],
            "mentions": [],
            "tags": [],
            "user": {},
            "thumbnail": None,
            "duration": 60,
            "published_at": None,
            "source": "tiktok",
            "platform": "tiktok",
            "provider": "tikwm",
            "author": "",
            "views": None,
            "engagement": {},
            "download_url": "http://testserver/api/v1/stream?t=fake-token",
            "stream_url": "http://testserver/api/v1/stream?t=fake-token",
            "formats": [
                {
                    "label": "1080p",
                    "type": "video",
                    "ext": "mp4",
                    "filesize": None,
                    "download_url": "http://testserver/api/v1/stream?t=fake-token",
                    "stream_url": "http://testserver/api/v1/stream?t=fake-token",
                    "format_id": "1080p",
                    "height": 1080,
                    "has_video": True,
                    "has_audio": True,
                }
            ],
        }

    def test_homepage_assets_exist_and_api_routes_available(self):
        response = main.homepage()
        self.assertEqual(Path(response.path).name, "index.html")
        self.assertTrue(Path(response.path).is_file())
        self.assertTrue((main.STATIC_DIR / "styles.css").is_file())
        self.assertTrue((main.STATIC_DIR / "app.js").is_file())

        paths = main.app.openapi()["paths"]
        self.assertIn("/api/extract", paths)
        self.assertIn("/v1/extract", paths)
        self.assertIn("/v1/{platform}/extract", paths)
        self.assertIn("/v1/{platform}/download", paths)
        self.assertIn("/v1/batch", paths)
        self.assertIn("/api/v1/stream", paths)
        self.assertIn("/v1/stream", paths)
        self.assertIn("/health", paths)

    def test_health_check(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["delivery_mode"], "proxy_stream")

    def test_invalid_stream_request_releases_concurrency_slot(self):
        for _ in range(5):
            response = self.client.get("/v1/stream", params={"t": "missing-token"})
            self.assertEqual(response.status_code, 404)

    def test_canonical_download_video(self):
        with patch("main.extract_video", return_value=self.fake_result):
            response = self.client.post("/v1/download", json={"url": "https://www.tiktok.com/@creator/video/123"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["title"], "Sample Video")
            self.assertEqual(response.json()["platform"], "tiktok")

    def test_platform_specific_download_success(self):
        with patch("main.extract_video", return_value=self.fake_result):
            response = self.client.post(
                "/v1/tiktok/download",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["title"], "Sample Video")

    def test_platform_mismatch_returns_422(self):
        response = self.client.post(
            "/v1/tiktok/download",
            json={"url": "https://www.facebook.com/reel/123456"},
        )
        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "platform_mismatch")
        self.assertEqual(detail["requested_platform"], "tiktok")
        self.assertEqual(detail["detected_platform"], "facebook")

    def test_batch_extract(self):
        batch_fake = {
            "success": True,
            "total_requested": 1,
            "total_downloaded": 1,
            "total_failed": 0,
            "downloaded": [{"source_url": "https://www.tiktok.com/@creator/video/123", **self.fake_result}],
            "failed": [],
        }
        with patch("main.extract_batch", return_value=batch_fake):
            response = self.client.post(
                "/v1/batch",
                json={"urls": ["https://www.tiktok.com/@creator/video/123"], "max_workers": 2},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["total_downloaded"], 1)


if __name__ == "__main__":
    unittest.main()
