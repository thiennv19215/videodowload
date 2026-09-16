import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.api_key_store import ApiKeyStore
from core.rate_limit import FixedWindowRateLimiter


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
        if not (main.WEB_OUT_DIR / "index.html").is_file():
            self.skipTest("Frontend static output is validated by the frontend build job")
        response = main.homepage()
        self.assertEqual(Path(response.path).name, "index.html")
        self.assertTrue((main.WEB_OUT_DIR / "index.html").is_file())
        self.assertTrue((main.WEB_OUT_DIR / "_next").is_dir())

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

    def test_validation_errors_use_structured_client_contract(self):
        response = self.client.post("/api/extract", json={"url": "not-a-url"})

        self.assertEqual(response.status_code, 422)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "validation_error")
        self.assertEqual(detail["message"], "Dữ liệu gửi lên chưa hợp lệ")
        self.assertTrue(detail["fields"])
        self.assertEqual(detail["fields"][0]["field"], "url")
        self.assertTrue(detail["request_id"].startswith("req_"))
        self.assertEqual(response.headers["X-Request-ID"], detail["request_id"])

    def test_http_errors_use_structured_client_contract(self):
        response = self.client.get("/v1/stream", params={"t": "missing-token"})

        self.assertEqual(response.status_code, 404)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "not_found")
        self.assertTrue(detail["message"])
        self.assertEqual(response.headers["X-Request-ID"], detail["request_id"])

    def test_public_rate_limit_429_uses_structured_client_contract(self):
        with patch.object(
            main.public_api_limiter,
            "check",
            return_value=(False, 0, 23),
        ):
            response = self.client.post(
                "/api/extract",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "23")
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "rate_limited")
        self.assertTrue(detail["message"])
        self.assertEqual(response.headers["X-Request-ID"], detail["request_id"])

    def test_public_rate_limit_unavailable_503_uses_structured_client_contract(self):
        with patch.object(
            main.public_api_limiter,
            "check",
            side_effect=main.RateLimitUnavailableError("rate limiter unavailable"),
        ):
            response = self.client.post(
                "/api/extract",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )

        self.assertEqual(response.status_code, 503)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "rate_limit_unavailable")
        self.assertEqual(detail["message"], "Bộ giới hạn lưu lượng tạm thời không khả dụng")
        self.assertEqual(response.headers["X-Request-ID"], detail["request_id"])

    def test_unexpected_errors_use_safe_structured_client_contract(self):
        client = TestClient(main.app, raise_server_exceptions=False)
        with patch("main.extract_video", side_effect=RuntimeError("secret provider detail")):
            response = client.post(
                "/api/extract",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )

        self.assertEqual(response.status_code, 500)
        detail = response.json()["detail"]
        self.assertEqual(detail["code"], "internal_error")
        self.assertNotIn("secret provider detail", detail["message"])
        self.assertEqual(response.headers["X-Request-ID"], detail["request_id"])

    def test_extract_error_hides_internal_detail_from_public_contract(self):
        error = main.ExtractError(
            "Không thể bóc dữ liệu từ URL này",
            code="extract_failed",
            detail="upstream secret URL and provider traceback",
        )
        with patch("main.extract_video", side_effect=error):
            response = self.client.post(
                "/api/extract",
                json={"url": "https://www.tiktok.com/@creator/video/123"},
            )

        self.assertEqual(response.status_code, 400)
        detail = response.json()["detail"]
        self.assertNotIn("detail", detail)
        self.assertNotIn("upstream secret URL", str(detail))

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

    def test_public_batch_rate_limit_is_weighted_by_url_count(self):
        limiter = FixedWindowRateLimiter("TEST_PUBLIC_BATCH_URLS", 2)
        with patch.dict(
            os.environ,
            {"TEST_PUBLIC_BATCH_URLS": "2"},
            clear=False,
        ), patch.object(main, "public_batch_limiter", limiter), patch(
            "main.extract_batch"
        ) as mock_extract_batch:
            response = self.client.post(
                "/api/batch",
                json={
                    "urls": [
                        "https://example.com/1",
                        "https://example.com/2",
                        "https://example.com/3",
                    ],
                    "max_workers": 2,
                },
            )

        self.assertEqual(response.status_code, 429)
        mock_extract_batch.assert_not_called()

    def test_public_channel_rejects_more_than_30_items(self):
        response = self.client.post(
            "/api/channel",
            json={"url": "https://www.youtube.com/@demo", "limit": 31},
        )
        self.assertEqual(response.status_code, 422)

    def test_channel_openapi_exposes_separate_public_and_backend_limits(self):
        paths = main.app.openapi()["paths"]
        public_limit = paths["/api/channel"]["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        backend_limit = paths["/v1/channel"]["post"]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        schemas = main.app.openapi()["components"]["schemas"]
        self.assertNotEqual(public_limit, backend_limit)
        self.assertEqual(schemas[public_limit.rsplit("/", 1)[-1]]["properties"]["limit"]["maximum"], 30)
        self.assertEqual(schemas[backend_limit.rsplit("/", 1)[-1]]["properties"]["limit"]["maximum"], 1000)

    def test_backend_channel_preserves_1000_item_contract(self):
        with patch("main.extract_channel", return_value={"count": 0, "items": []}):
            response = self.client.post(
                "/v1/channel",
                headers=self.api_headers,
                json={"url": "https://www.youtube.com/@demo", "limit": 1000},
            )
        self.assertEqual(response.status_code, 200)

    def test_systemd_unit_uses_one_non_root_worker(self):
        unit = (Path(__file__).parents[1] / "video-downloader.service").read_text(
            encoding="utf-8"
        )
        self.assertIn("User=www-data", unit)
        self.assertIn("--workers 1", unit)
        self.assertIn("StateDirectory=video-downloader", unit)
        self.assertIn("ReadWritePaths=/var/lib/video-downloader", unit)
        self.assertNotIn("User=root", unit)

    def test_docker_runtime_keeps_in_memory_state_on_one_worker_and_proxy(self):
        root = Path(__file__).parents[1]
        dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
        compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn('"--workers", "1"', dockerfile)
        self.assertIn('STREAM_DELIVERY_MODE: "proxy"', compose)
        self.assertIn('ALLOW_DIRECT_CDN_REDIRECTS: "false"', compose)
        self.assertNotIn('STREAM_DELIVERY_MODE: "auto_redirect"', compose)

    def test_one_click_deploy_blocks_root_and_hardens_local_state(self):
        script = (Path(__file__).parents[1] / "deploy.sh").read_text(encoding="utf-8")
        self.assertIn('if [ "$(id -u)" -eq 0 ]', script)
        self.assertIn("chmod 600 .env", script)
        self.assertIn("chmod 700 state", script)
        self.assertIn("NoNewPrivileges=true", script)
        self.assertIn("--workers 1 --no-access-log", script)

    def test_deploy_requires_known_host_verification(self):
        script = (Path(__file__).parents[1] / "deploy_to_vps.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("StrictHostKeyChecking=yes", script)
        self.assertIn("DEPLOY_KNOWN_HOSTS", script)
        self.assertNotIn("StrictHostKeyChecking=no", script)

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

    def test_dynamic_key_can_be_issued_used_and_revoked(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = ApiKeyStore(str(Path(temp_dir) / "api_keys.sqlite3"))
            with patch.object(main, "dynamic_api_key_store", store), patch(
                "core.auth.dynamic_api_key_store", store
            ):
                issued = store.issue(
                    client_id="service-a",
                    description="Test integration",
                    expires_in_days=30,
                )
                self.assertIn("api_key", issued)
                self.assertEqual(issued["client_id"], "service-a")

                with patch("main.extract_video", return_value=self.fake_result):
                    use_response = self.client.post(
                        "/v1/extract",
                        headers={"X-API-Key": issued["api_key"]},
                        json={"url": "https://www.tiktok.com/@creator/video/123"},
                    )
                self.assertEqual(use_response.status_code, 200)

                listed = store.list_keys(include_inactive=False)[0]
                self.assertNotIn("api_key", listed)
                self.assertEqual(listed["client_id"], "service-a")

                revoked = store.revoke(issued["key_id"])
                self.assertTrue(revoked)

                rejected_response = self.client.post(
                    "/v1/extract",
                    headers={"X-API-Key": issued["api_key"]},
                    json={"url": "https://www.tiktok.com/@creator/video/123"},
                )
                self.assertEqual(rejected_response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
