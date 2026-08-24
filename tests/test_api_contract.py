import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.rate_limit import RateLimitUnavailableError


class ApiContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_homepage_assets_exist_and_api_routes_available(self):
        response = main.homepage()
        self.assertEqual(Path(response.path).name, "index.html")
        self.assertTrue(Path(response.path).is_file())
        self.assertTrue((main.STATIC_DIR / "styles.css").is_file())
        self.assertTrue((main.STATIC_DIR / "app.js").is_file())

        paths = main.app.openapi()["paths"]
        self.assertIn("post", paths["/api/extract"])
        self.assertIn("post", paths["/api/channel"])
        self.assertIn("get", paths["/api/v1/stream"])
        self.assertIn("get", paths["/health"])

    def test_health_check(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["delivery_mode"], "proxy_stream")

    def test_invalid_stream_request_releases_concurrency_slot(self):
        for _ in range(5):
            response = self.client.get("/api/v1/stream", params={"t": "missing-token"})
            self.assertEqual(response.status_code, 404)

    def test_extract_video_success(self):
        fake_result = {
            "video_id": "demo-1",
            "webpage_url": "https://example.com/video",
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
            "source": "generic",
            "platform": "generic",
            "provider": "direct",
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
        with patch("main.extract_video", return_value=fake_result):
            response = self.client.post("/api/extract", json={"url": "https://example.com/video"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["title"], "Sample Video")


if __name__ == "__main__":
    unittest.main()
