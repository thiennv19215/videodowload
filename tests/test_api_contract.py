import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, Response

import main
import lite_main
from fastapi.testclient import TestClient
from core.auth import ApiPrincipal, authenticate_partner_key, require_admin_api_key
from core.models import BatchDownloadRequest
from core.ytdlp_runner import check_video_stream


class ApiContractTests(unittest.TestCase):
    def test_homepage_assets_exist_and_api_routes_remain_available(self):
        response = main.downloader_homepage()
        self.assertEqual(Path(response.path).name, "index.html")
        self.assertTrue(Path(response.path).is_file())
        self.assertTrue((main.STATIC_DIR / "styles.css").is_file())
        self.assertTrue((main.STATIC_DIR / "app.js").is_file())
        paths = main.app.openapi()["paths"]
        self.assertIn("post", paths["/api/extract"])
        self.assertIn("post", paths["/api/channel"])

        lite_paths = lite_main.app.openapi()["paths"]
        self.assertIn("post", lite_paths["/api/extract"])
        self.assertNotIn("/api/partner/v1/jobs", lite_paths)
        self.assertNotIn("/api/zip", lite_paths)

    def test_public_download_models_do_not_expose_filesystem_paths(self):
        schema = main.app.openapi()["components"]["schemas"]
        download_properties = schema["DownloadRequest"]["properties"]
        batch_properties = schema["BatchDownloadRequest"]["properties"]

        self.assertNotIn("dest_dir", download_properties)
        self.assertNotIn("custom_filename", download_properties)
        self.assertNotIn("dest_dir", batch_properties)
        self.assertEqual(set(download_properties), {"url", "platform"})
        platform_request = schema["PlatformExtractRequest"]
        self.assertEqual(set(platform_request["required"]), {"url"})
        response_properties = schema["DownloadResponse"]["properties"]
        self.assertIn("request_id", response_properties)
        self.assertIn("expires_in", response_properties)
        response_schema = main.app.openapi()["paths"]["/api/v1/download"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(response_schema["$ref"], "#/components/schemas/DownloadResponse")
        format_properties = schema["MediaFormatResponse"]["properties"]
        self.assertNotIn("url", format_properties)
        self.assertIn("download_url", format_properties)
        self.assertIn("stream_url", format_properties)

    def test_api_and_admin_keys_are_separate(self):
        with patch.dict(
            os.environ,
            {"API_KEY": "download-secret", "ADMIN_API_KEY": "admin-secret"},
            clear=False,
        ):
            principal = authenticate_partner_key("download-secret", None)
            self.assertEqual(principal.client_id, "default")
            require_admin_api_key("admin-secret", None)
            with self.assertRaises(HTTPException):
                require_admin_api_key("download-secret", None)

    def test_multiple_partner_keys_resolve_distinct_client_ids(self):
        with patch.dict(
            os.environ,
            {
                "API_KEY": "legacy-secret",
                "PARTNER_API_KEYS_JSON": '{"partner-a":"secret-a","partner-b":"secret-b"}',
                "PARTNER_API_KEYS": "",
            },
            clear=False,
        ):
            self.assertEqual(authenticate_partner_key("secret-a", None).client_id, "partner-a")
            self.assertEqual(authenticate_partner_key("secret-b", None).client_id, "partner-b")
            self.assertEqual(authenticate_partner_key("legacy-secret", None).client_id, "default")

    def test_openapi_declares_auth_only_for_protected_contract(self):
        schema = main.app.openapi()
        security_schemes = schema["components"]["securitySchemes"]
        self.assertIn("ApiKeyAuth", security_schemes)
        self.assertIn("BearerAuth", security_schemes)
        self.assertIsNone(schema["paths"]["/api/extract"]["post"].get("security"))
        self.assertEqual(
            schema["paths"]["/api/v1/download"]["post"]["security"],
            [{"ApiKeyAuth": []}, {"BearerAuth": []}],
        )
        self.assertEqual(
            schema["paths"]["/api/partner/v1/{platform}/download"]["post"]["security"],
            [{"ApiKeyAuth": []}, {"BearerAuth": []}],
        )
        self.assertEqual(
            schema["paths"]["/api/partner/v1/extract"]["post"]["security"],
            [{"ApiKeyAuth": []}, {"BearerAuth": []}],
        )
        self.assertTrue(schema["paths"]["/api/v1/extract"]["post"]["deprecated"])

    def test_platform_download_route_rejects_mismatched_url(self):
        client = TestClient(main.app)
        with patch.dict(os.environ, {"API_KEY": "partner-secret"}, clear=False):
            response = client.post(
                "/api/partner/v1/tiktok/download",
                headers={"X-API-Key": "partner-secret"},
                json={"url": "https://www.facebook.com/share/v/example/"},
            )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"]["code"], "platform_mismatch")
        self.assertEqual(response.json()["detail"]["detected_platform"], "facebook")

    def test_canonical_extract_auto_detects_platform_and_returns_request_id(self):
        client = TestClient(main.app)
        extracted = {
            "video_id": "fb-1",
            "webpage_url": "https://www.facebook.com/share/v/example/",
            "title": "Demo",
            "caption": "Demo",
            "description": "Demo",
            "content": "Demo",
            "hashtags": [],
            "mentions": [],
            "tags": [],
            "user": {},
            "thumbnail": None,
            "duration": 10,
            "published_at": None,
            "source": "facebook",
            "platform": "facebook",
            "provider": "yt-dlp",
            "author": "",
            "views": None,
            "engagement": {},
            "download_url": "https://api.example/api/partner/v1/stream?t=token",
            "stream_url": "https://api.example/api/partner/v1/stream?t=token",
            "formats": [],
        }
        with patch.dict(
            os.environ,
            {"API_KEY": "partner-secret", "LIGHTWEIGHT_TOKEN_TTL_SECONDS": "900"},
            clear=False,
        ), patch.object(
            main, "extract_video", return_value=extracted
        ) as extract_mock:
            response = client.post(
                "/api/partner/v1/extract",
                headers={"X-API-Key": "partner-secret"},
                json={"url": "https://www.facebook.com/share/v/example/"},
            )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["platform"], "facebook")
        self.assertEqual(payload["request_id"], response.headers["X-Request-ID"])
        self.assertEqual(payload["expires_in"], 900)
        self.assertEqual(
            extract_mock.call_args.kwargs["stream_path"],
            "/api/partner/v1/stream",
        )

    def test_invalid_stream_requests_release_concurrency_slot(self):
        client = TestClient(main.app)
        for _ in range(10):
            response = client.get("/api/stream", params={"t": "missing-token"})
            self.assertEqual(response.status_code, 404)

    def test_partner_quota_is_enforced_before_handler(self):
        client = TestClient(main.app)
        with patch.dict(os.environ, {"API_KEY": "partner-secret"}, clear=False), patch(
            "core.auth.partner_api_limiter.check", return_value=(False, 0, 42)
        ):
            response = client.post(
                "/api/v1/download",
                headers={"X-API-Key": "partner-secret"},
                json={"url": "https://example.com/video"},
            )
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers["Retry-After"], "42")

    def test_health_is_degraded_when_required_redis_is_unavailable(self):
        response = Response()
        with patch.dict(
            os.environ,
            {"TOKEN_STORE_REDIS_REQUIRED": "true", "RATE_LIMIT_REDIS_REQUIRED": "true"},
            clear=False,
        ), patch.object(main, "_queue_snapshot", return_value={"available": False}):
            payload = main.health_check(response)
        self.assertEqual(response.status_code, 503)
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["status"], "degraded")

    def test_batch_returns_direct_formats_without_filesystem_paths(self):
        response = {
            "success": True,
            "total_requested": 1,
            "total_downloaded": 1,
            "total_failed": 0,
            "downloaded": [
                {
                    "success": True,
                    "source_url": "https://www.youtube.com/watch?v=abc",
                    "formats": [
                        {
                            "download_url": "https://api.example/api/stream?t=token",
                            "stream_url": "https://api.example/api/stream?t=token",
                        }
                    ],
                }
            ],
            "failed": [],
        }
        request = BatchDownloadRequest(urls=["https://www.youtube.com/watch?v=abc"])

        with patch.object(main, "extract_batch", return_value=response), patch.object(
            main.partner_batch_limiter, "check", return_value=(True, 9, 0)
        ):
            result = main.download_batch_videos(request, None, ApiPrincipal("test-partner"))

        item = result["downloaded"][0]
        self.assertEqual(
            item["formats"][0]["download_url"],
            "https://api.example/api/stream?t=token",
        )
        self.assertNotIn("url", item["formats"][0])
        self.assertNotIn("file_path", item)

    def test_ffprobe_rejection_is_not_treated_as_valid_video(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            candidate = Path(temp_dir, "not-video.mp4")
            candidate.write_bytes(b"x" * 20_000)
            failed_probe = subprocess.CompletedProcess([], 1, "", "invalid")
            with patch("core.ytdlp_runner.shutil.which", return_value="ffprobe"), patch(
                "core.ytdlp_runner.subprocess.run", return_value=failed_probe
            ):
                self.assertFalse(check_video_stream(str(candidate)))


if __name__ == "__main__":
    unittest.main()
