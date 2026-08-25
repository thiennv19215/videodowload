import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.api_key_store import ApiKeyStore


class ApiContractTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(
            os.environ,
            {
                "API_KEY": "test-api-key",
            },
            clear=False,
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(main.app)
        self.api_headers = {"X-API-Key": "test-api-key"}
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
        security_schemes = main.app.openapi()["components"]["securitySchemes"]
        self.assertIn("ApiKeyAuth", security_schemes)
        self.assertTrue(paths["/v1/extract"]["post"]["security"])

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
            response = self.client.post(
                "/v1/download",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
                headers=self.api_headers,
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["title"], "Sample Video")
            self.assertEqual(response.json()["platform"], "tiktok")

    def test_platform_specific_download_success(self):
        with patch("main.extract_video", return_value=self.fake_result):
            response = self.client.post(
                "/v1/tiktok/download",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
                headers=self.api_headers,
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["title"], "Sample Video")

    def test_platform_mismatch_returns_422(self):
        response = self.client.post(
            "/v1/tiktok/download",
            json={"url": "https://www.facebook.com/reel/123456"},
            headers=self.api_headers,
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
                headers=self.api_headers,
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["total_downloaded"], 1)

    def test_backend_route_rejects_missing_api_key(self):
        response = self.client.post(
            "/v1/extract",
            json={"url": "https://www.tiktok.com/@creator/video/123"},
        )
        self.assertEqual(response.status_code, 401)

    def test_public_extract_route_does_not_require_api_key(self):
        with patch("main.extract_video", return_value=self.fake_result):
            response = self.client.post(
                "/api/extract",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )
        self.assertEqual(response.status_code, 200)

    def test_telegram_webhook_is_disabled_in_polling_mode(self):
        with patch.object(main.telegram_bot, "token", "test-token"), patch.object(
            main.telegram_bot, "mode", "polling"
        ):
            response = self.client.post("/v1/telegram/webhook", json={})
        self.assertEqual(response.status_code, 409)

    def test_telegram_webhook_requires_secret(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_WEBHOOK_SECRET": "test-webhook-secret"},
            clear=False,
        ), patch.object(main.telegram_bot, "token", "test-token"), patch.object(
            main.telegram_bot, "mode", "webhook"
        ):
            response = self.client.post("/v1/telegram/webhook", json={})
        self.assertEqual(response.status_code, 401)

    def test_telegram_webhook_accepts_configured_secret(self):
        with patch.dict(
            os.environ,
            {"TELEGRAM_WEBHOOK_SECRET": "test-webhook-secret"},
            clear=False,
        ), patch.object(main.telegram_bot, "token", "test-token"), patch.object(
            main.telegram_bot, "mode", "webhook"
        ), patch.object(main.telegram_bot, "submit_message", return_value=True):
            response = self.client.post(
                "/v1/telegram/webhook",
                json={"message": {"chat": {"id": 1}, "text": "/start"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook-secret"},
            )
        self.assertEqual(response.status_code, 200)

    def test_admin_can_issue_use_list_and_revoke_dynamic_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ApiKeyStore(str(Path(temp_dir) / "api_keys.sqlite3"))
            with patch.dict(
                os.environ,
                {"ADMIN_API_KEY": "test-admin-key"},
                clear=False,
            ), patch.object(main, "dynamic_api_key_store", store), patch(
                "core.auth.dynamic_api_key_store", store
            ):
                issued_response = self.client.post(
                    "/v1/admin/api-keys",
                    headers={"X-API-Key": "test-admin-key"},
                    json={
                        "client_id": "service-a",
                        "description": "Test integration",
                        "expires_in_days": 30,
                    },
                )
                self.assertEqual(issued_response.status_code, 201)
                issued = issued_response.json()

                with patch("main.extract_video", return_value=self.fake_result):
                    use_response = self.client.post(
                        "/v1/extract",
                        headers={"X-API-Key": issued["api_key"]},
                        json={"url": "https://www.tiktok.com/@creator/video/123"},
                    )
                self.assertEqual(use_response.status_code, 200)

                list_response = self.client.get(
                    "/v1/admin/api-keys",
                    headers={"X-API-Key": "test-admin-key"},
                )
                self.assertEqual(list_response.status_code, 200)
                listed = list_response.json()["items"][0]
                self.assertNotIn("api_key", listed)
                self.assertEqual(listed["client_id"], "service-a")

                revoke_response = self.client.delete(
                    f"/v1/admin/api-keys/{issued['key_id']}",
                    headers={"X-API-Key": "test-admin-key"},
                )
                self.assertEqual(revoke_response.status_code, 200)

                rejected_response = self.client.post(
                    "/v1/extract",
                    headers={"X-API-Key": issued["api_key"]},
                    json={"url": "https://www.tiktok.com/@creator/video/123"},
                )
                self.assertEqual(rejected_response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
