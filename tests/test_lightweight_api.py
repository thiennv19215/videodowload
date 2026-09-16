import io
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import core.stream as stream_module
import main
from core.lightweight_api import (
    ExpiringTokenStore,
    ExtractCoordinator,
    ExtractError,
    UpstreamStreamError,
    extract_batch,
    extract_channel,
    extract_video,
    iter_stream_proxy,
    open_stream_proxy,
    resolve_direct_redirect,
    stream_target,
)
from core.models import ExtractResponse

VIDEO_INFO = {
    "id": "video-123",
    "webpage_url": "https://example.com/watch/1",
    "title": "Demo video",
    "description": "Nội dung đầy đủ #ViệtNam #video cùng @creator.name",
    "thumbnail": "https://example.com/thumbnail.jpg",
    "duration": 12,
    "extractor_key": "YouTube",
    "uploader": "Demo author",
    "uploader_id": "demo-author",
    "channel_id": "channel-123",
    "channel_url": "https://example.com/@demo-author",
    "view_count": 123,
    "like_count": 45,
    "comment_count": 6,
    "repost_count": 7,
    "timestamp": 1704067200,
    "tags": ["demo", "video"],
    "formats": [
        {
            "format_id": "18",
            "url": "https://example.com/video.mp4",
            "ext": "mp4",
            "height": 360,
            "vcodec": "avc1",
            "acodec": "mp4a",
            "filesize": 10,
        },
        {
            "format_id": "140",
            "url": "https://example.com/audio.m4a",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a",
            "abr": 128,
            "filesize": 5,
        },
    ],
}

FACEBOOK_SPLIT_INFO = {
    **VIDEO_INFO,
    "webpage_url": "https://www.facebook.com/reel/123",
    "extractor_key": "Facebook",
    "formats": [
        {
            "format_id": "dash-video",
            "url": "https://cdn.example.com/video.mp4",
            "ext": "mp4",
            "height": 1080,
            "vcodec": "avc1",
            "acodec": "none",
            "filesize": 100,
        },
        {
            "format_id": "dash-audio",
            "url": "https://cdn.example.com/audio.m4a",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a",
            "abr": 128,
            "filesize": 20,
        },
    ],
}


class LightweightApiTests(unittest.TestCase):
    def test_extract_coordinator_caches_and_collapses_duplicate_work(self):
        coordinator = ExtractCoordinator()
        started = threading.Event()
        release = threading.Event()
        calls = []

        def producer():
            calls.append("called")
            started.set()
            release.wait(timeout=2)
            return {"title": "cached"}

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(coordinator.run, "same-url", producer, 60)
            self.assertTrue(started.wait(timeout=1))
            second = executor.submit(coordinator.run, "same-url", producer, 60)
            release.set()
            self.assertEqual(first.result(timeout=2)["title"], "cached")
            self.assertEqual(second.result(timeout=2)["title"], "cached")

        self.assertEqual(calls, ["called"])
        self.assertEqual(
            coordinator.run("same-url", lambda: {"title": "new"}, 60)["title"],
            "cached",
        )
        self.assertTrue(coordinator.invalidate("same-url"))
        self.assertEqual(
            coordinator.run("same-url", lambda: {"title": "new"}, 60)["title"],
            "new",
        )

    def test_extract_coordinator_snapshot_matches_configured_limit(self):
        with patch.dict(os.environ, {"MAX_CONCURRENT_EXTRACTS": "7"}):
            coordinator = ExtractCoordinator()
            self.assertEqual(coordinator.snapshot()["max_concurrent"], 7)

    def test_public_compatibility_routes_are_registered(self):
        paths = main.app.openapi()["paths"]
        self.assertIn("post", paths["/api/extract"])
        self.assertIn("get", paths["/api/stream"])
        self.assertIn("post", paths["/api/channel"])
        self.assertNotIn("/api/zip", paths)

    def test_batch_uses_requested_concurrency_on_shared_executor(self):
        active = 0
        peak = 0
        lock = threading.Lock()

        def fake_extract(url, base_url, stream_path="/api/stream"):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            time.sleep(0.03)
            with lock:
                active -= 1
            return {"title": url, "download_url": f"{base_url}/api/stream?t=x", "formats": []}

        urls = [f"https://example.com/{index}" for index in range(6)]
        with patch("core.lightweight_api.extract_video", side_effect=fake_extract):
            result = extract_batch(urls, 2, "https://api.example")

        self.assertEqual(result["total_downloaded"], 6)
        self.assertLessEqual(peak, 2)

    def test_batch_failure_does_not_expose_provider_exception(self):
        with patch(
            "core.lightweight_api.extract_video",
            side_effect=RuntimeError("secret upstream URL and traceback"),
        ):
            result = extract_batch(
                ["https://example.com/video"],
                1,
                "https://api.example",
            )

        self.assertEqual(result["total_failed"], 1)
        self.assertEqual(result["failed"][0]["code"], "extract_failed")
        self.assertNotIn("secret upstream URL", result["failed"][0]["error"])

    def test_extract_returns_clean_formats_and_resolvable_tokens(self):
        with patch("core.lightweight_api._extract_raw", return_value=VIDEO_INFO), patch(
            "core.lightweight_api.validate_public_http_url",
            side_effect=lambda value, resolve_dns=False: value,
        ):
            result = extract_video("https://example.com/watch/1", "https://api.example")

        self.assertEqual(result["title"], "Demo video")
        self.assertEqual(result["source"], "youtube")
        self.assertEqual(result["provider"], "yt-dlp")
        self.assertEqual(result["video_id"], "video-123")
        self.assertEqual(result["caption"], VIDEO_INFO["description"])
        self.assertEqual(result["content"], VIDEO_INFO["description"])
        self.assertEqual(result["hashtags"], ["#ViệtNam", "#video"])
        self.assertEqual(result["mentions"], ["@creator.name"])
        self.assertEqual(result["user"]["username"], "demo-author")
        self.assertEqual(result["user"]["display_name"], "Demo author")
        self.assertEqual(result["engagement"]["likes"], 45)
        self.assertEqual(result["published_at"], "2024-01-01T00:00:00Z")
        self.assertTrue(result["download_url"].startswith("https://api.example/api/stream?t="))
        self.assertEqual(len(result["formats"]), 2)
        self.assertTrue(result["formats"][0]["has_audio"])
        self.assertNotIn("url", result["formats"][0])
        self.assertNotIn("direct_url", result["formats"][0])
        self.assertEqual(
            result["formats"][0]["download_url"],
            result["formats"][0]["stream_url"],
        )
        validated = ExtractResponse.model_validate(result)
        self.assertEqual(validated.user.username, "demo-author")
        token = result["formats"][0]["download_url"].split("t=", 1)[1]
        self.assertEqual(stream_target(token)["url"], "https://example.com/video.mp4")

    def test_facebook_video_only_format_is_paired_with_audio(self):
        with patch("core.lightweight_api._extract_raw", return_value=FACEBOOK_SPLIT_INFO), patch(
            "core.service.validate_public_http_url",
            side_effect=lambda value, resolve_dns=False: value,
        ):
            result = extract_video(
                "https://www.facebook.com/reel/123", "https://api.example"
            )

        video_format = next(item for item in result["formats"] if item["type"] == "video")
        self.assertEqual(video_format["label"], "1080p")
        self.assertEqual(video_format["ext"], "mp4")
        self.assertTrue(video_format["has_video"])
        self.assertTrue(video_format["has_audio"])
        self.assertEqual(result["download_url"], video_format["download_url"])
        token = video_format["download_url"].split("t=", 1)[1]
        payload = stream_target(token)
        self.assertEqual(payload["url"], "https://cdn.example.com/video.mp4")
        self.assertEqual(payload["audio_url"], "https://cdn.example.com/audio.m4a")

    def test_merged_proxy_returns_mp4_and_removes_temporary_files(self):
        def fake_download(_url, _headers, destination, _remaining_bytes):
            with open(destination, "wb") as output:
                output.write(b"track")
            return 5

        def fake_ffmpeg(command, **_kwargs):
            with open(command[-1], "wb") as output:
                output.write(b"merged-media")
            return Mock(returncode=0)

        with tempfile.TemporaryDirectory() as merge_root, patch.dict(
            os.environ, {"MERGE_TEMP_DIR": merge_root}
        ), patch.object(
            stream_module, "_download_merge_input", side_effect=fake_download
        ), patch.object(stream_module.subprocess, "run", side_effect=fake_ffmpeg) as run:
            response, status, headers = stream_module._open_merged_proxy(
                {
                    "url": "https://cdn.example.com/video.mp4",
                    "audio_url": "https://cdn.example.com/audio.m4a",
                    "title": "Facebook demo",
                }
            )
            merge_dir = response._temp_dir
            body = b"".join(iter_stream_proxy(response))

        self.assertEqual(status, 200)
        self.assertEqual(body, b"merged-media")
        self.assertEqual(headers["Content-Type"], "video/mp4")
        self.assertFalse(os.path.exists(merge_dir))
        command = run.call_args.args[0]
        self.assertIn("-map", command)
        self.assertIn("1:a:0", command)

    def test_batch_extracts_without_downloading_files(self):
        direct = {
            "title": "Direct",
            "formats": [{"download_url": "https://api.example/api/stream?t=token"}],
        }
        with patch("core.lightweight_api.extract_video", return_value=direct):
            result = extract_batch(["https://example.com/watch/1"], 3, "https://api.example")
        self.assertEqual(result["total_downloaded"], 1)
        self.assertEqual(
            result["downloaded"][0]["formats"][0]["download_url"],
            "https://api.example/api/stream?t=token",
        )
        self.assertNotIn("file_path", result["downloaded"][0])

    def test_channel_uses_flat_items(self):
        raw = {
            "extractor_key": "YouTubeTab",
            "entries": [
                {
                    "id": "abc123",
                    "ie_key": "Youtube",
                    "title": "One",
                    "thumbnail": "https://example.com/one.jpg",
                }
            ],
        }
        with patch("core.lightweight_api._extract_raw", return_value=raw):
            result = extract_channel("https://example.com/channel", 30)
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["items"][0]["url"], "https://www.youtube.com/watch?v=abc123")

    def test_channel_without_entries_is_a_structured_not_found_error(self):
        with patch(
            "core.lightweight_api._extract_raw",
            return_value={"extractor_key": "TikTok", "entries": []},
        ), self.assertRaises(ExtractError) as raised:
            extract_channel("https://www.tiktok.com/@missing", 30)

        self.assertEqual(raised.exception.code, "channel_empty")
        self.assertEqual(raised.exception.status_code, 404)

    def test_channel_with_unusable_entries_is_a_gateway_error(self):
        raw = {
            "extractor_key": "TikTok",
            "entries": [{"id": "123", "title": "Missing URL"}],
        }
        with patch("core.lightweight_api._extract_raw", return_value=raw), self.assertRaises(
            ExtractError
        ) as raised:
            extract_channel("https://www.tiktok.com/@creator", 30)

        self.assertEqual(raised.exception.code, "invalid_channel_response")
        self.assertEqual(raised.exception.status_code, 502)

    def test_token_kind_isolated(self):
        store = ExpiringTokenStore()
        token = store.issue("stream", {"url": "https://example.com"}, ttl_seconds=60)
        self.assertEqual(store.get(token, "stream")["url"], "https://example.com")
        with self.assertRaises(ValueError):
            store.get(token, "other")

    def test_token_use_is_limited_without_breaking_range_retries(self):
        store = ExpiringTokenStore()
        token = store.issue("stream", {"url": "https://example.com"}, ttl_seconds=60)
        self.assertEqual(store.reserve_use(token, "stream", 2)["url"], "https://example.com")
        self.assertEqual(store.reserve_use(token, "stream", 2)["url"], "https://example.com")
        with self.assertRaises(ValueError):
            store.reserve_use(token, "stream", 2)

    def test_token_cache_eviction_removes_use_count(self):
        store = ExpiringTokenStore()
        with patch.dict(os.environ, {"LIGHTWEIGHT_TOKEN_CACHE_SIZE": "100"}):
            first_token = store.issue("stream", {"url": "https://example.com/0"})
            for index in range(100):
                store.issue("stream", {"url": f"https://example.com/{index + 1}"})

        self.assertNotIn(first_token, store._items)
        self.assertNotIn(first_token, store._use_counts)
        self.assertEqual(len(store._items), len(store._use_counts))

    def test_stream_proxy_forwards_range_and_returns_attachment(self):
        store = ExpiringTokenStore()
        token = store.issue(
            "stream",
            {
                "url": "https://cdn.example.com/video.mp4",
                "headers": {"Referer": "https://provider.example/"},
                "title": "Video thử nghiệm",
                "ext": "mp4",
            },
            ttl_seconds=60,
        )
        response = io.BytesIO(b"data")
        response.headers = {
            "Content-Type": "video/mp4",
            "Content-Length": "4",
            "Content-Range": "bytes 0-3/4",
            "Accept-Ranges": "bytes",
        }
        response.status = 206
        opener = Mock()
        opener.open.return_value = response

        with patch("core.lightweight_api.token_store", store), patch(
            "core.lightweight_api.validate_public_http_url",
            side_effect=lambda value, resolve_dns=False: value,
        ), patch("core.lightweight_api.build_opener", return_value=opener):
            upstream, status, headers = open_stream_proxy(token, "bytes=0-3")
            streamed = b"".join(iter_stream_proxy(upstream))

        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header("Range"), "bytes=0-3")
        self.assertEqual(request.get_header("Referer"), "https://provider.example/")
        self.assertEqual(status, 206)
        self.assertEqual(headers["Content-Range"], "bytes 0-3/4")
        self.assertNotIn("Content-Length", headers)
        self.assertIn("attachment;", headers["Content-Disposition"])
        self.assertEqual(streamed, b"data")

    def test_stream_proxy_refreshes_rejected_cached_media_url(self):
        store = ExpiringTokenStore()
        original_token = store.issue(
            "stream",
            {
                "url": "https://bad-cdn.example/video.mp4",
                "source_url": "https://www.tiktok.com/@creator/video/123",
                "provider": "generic",
                "headers": {},
                "title": "Video",
                "ext": "mp4",
            },
        )
        fresh_token = store.issue(
            "stream",
            {
                "url": "https://fresh-cdn.example/video.mp4",
                "source_url": "https://www.tiktok.com/@creator/video/123",
                "provider": "tiktok",
                "headers": {},
                "title": "Video",
                "ext": "mp4",
            },
        )
        fresh_response = io.BytesIO(b"x")
        fresh_response.headers = {"Content-Length": "1", "Content-Type": "video/mp4"}
        fresh_response.status = 206
        opener = Mock()
        opener.open.side_effect = [
            HTTPError("https://bad-cdn.example/video.mp4", 403, "Forbidden", {}, None),
            fresh_response,
        ]

        with (
            patch("core.lightweight_api.token_store", store),
            patch(
                "core.lightweight_api.validate_public_http_url",
                side_effect=lambda value, resolve_dns=False: value,
            ),
            patch("core.lightweight_api.build_opener", return_value=opener),
            patch("core.lightweight_api.invalidate_video_extract") as invalidate,
            patch(
                "core.lightweight_api.extract_video",
                return_value={
                    "download_url": f"http://stream-refresh.invalid/api/stream?t={fresh_token}"
                },
            ),
        ):
            upstream, status, _headers = open_stream_proxy(original_token, "bytes=0-0")
            streamed = b"".join(iter_stream_proxy(upstream))

        self.assertEqual(status, 206)
        self.assertEqual(streamed, b"x")
        self.assertEqual(
            store.get(original_token, "stream")["url"],
            "https://fresh-cdn.example/video.mp4",
        )
        invalidate.assert_called_once()

    def test_stream_proxy_rejects_truncated_upstream_body(self):
        response = io.BytesIO(b"data")
        response.headers = {"Content-Length": "8"}
        with self.assertRaisesRegex(UpstreamStreamError, "trước khi truyền đủ"):
            b"".join(iter_stream_proxy(response))

    def test_stream_proxy_stops_after_total_deadline(self):
        response = io.BytesIO(b"data")
        with (
            patch.dict(os.environ, {"MAX_STREAM_DURATION_SECONDS": "30"}),
            patch("core.lightweight_api.time.monotonic", side_effect=[0.0, 31.0]),
            self.assertRaises(UpstreamStreamError),
        ):
            b"".join(iter_stream_proxy(response))

    def test_direct_redirect_resolution_and_endpoint(self):
        store = ExpiringTokenStore()
        direct_token = store.issue(
            "stream",
            {
                "url": "https://v16-webapp-prime.tiktok.com/video.mp4",
                "can_redirect": True,
                "title": "TikTok Direct",
            },
        )
        indirect_token = store.issue(
            "stream",
            {
                "url": "https://rr1---sn-abc.googlevideo.com/videoplayback",
                "can_redirect": False,
                "title": "YouTube Proxy",
            },
        )
        merged_token = store.issue(
            "stream",
            {
                "url": "https://video.xx.fbcdn.net/v/t39/video.mp4",
                "audio_url": "https://video.xx.fbcdn.net/v/t39/audio.mp4",
                "can_redirect": True,
                "title": "Facebook Merged",
            },
        )

        with patch("core.lightweight_api.token_store", store):
            self.assertEqual(
                resolve_direct_redirect(direct_token),
                "https://v16-webapp-prime.tiktok.com/video.mp4",
            )
            self.assertIsNone(resolve_direct_redirect(indirect_token))
            self.assertIsNone(resolve_direct_redirect(merged_token))

        from fastapi.testclient import TestClient
        client = TestClient(main.app)

        with patch("main.resolve_direct_redirect") as redirect, patch(
            "main.open_stream_proxy",
            side_effect=ValueError("proxy fallback"),
        ), patch.dict(
            os.environ,
            {
                "STREAM_DELIVERY_MODE": "auto_redirect",
                "ALLOW_DIRECT_CDN_REDIRECTS": "false",
            },
        ):
            blocked = client.get(
                f"/api/v1/stream?t={direct_token}&direct=1",
                follow_redirects=False,
            )
            self.assertEqual(blocked.status_code, 400)
            redirect.assert_not_called()

        with patch(
            "main.resolve_direct_redirect",
            return_value="https://v16-webapp-prime.tiktok.com/video.mp4",
        ), patch.dict(os.environ, {"ALLOW_DIRECT_CDN_REDIRECTS": "true"}):
            res = client.get(f"/api/v1/stream?t={direct_token}&direct=1", follow_redirects=False)
            self.assertEqual(res.status_code, 307)
            self.assertEqual(res.headers["location"], "https://v16-webapp-prime.tiktok.com/video.mp4")

            with patch.dict(
                os.environ,
                {
                    "STREAM_DELIVERY_MODE": "auto_redirect",
                    "ALLOW_DIRECT_CDN_REDIRECTS": "true",
                },
            ):
                res2 = client.get(f"/api/v1/stream?t={direct_token}", follow_redirects=False)
                self.assertEqual(res2.status_code, 307)
                self.assertEqual(res2.headers["location"], "https://v16-webapp-prime.tiktok.com/video.mp4")


if __name__ == "__main__":
    unittest.main()
