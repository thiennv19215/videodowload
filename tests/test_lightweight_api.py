import io
import threading
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import main

from core.lightweight_api import (
    ExtractCoordinator,
    ExpiringTokenStore,
    create_zip_token,
    extract_batch,
    extract_channel,
    extract_video,
    iter_stream_proxy,
    iter_streaming_zip,
    open_stream_proxy,
    stream_target,
    token_store,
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

    def test_public_compatibility_routes_are_registered(self):
        paths = main.app.openapi()["paths"]
        self.assertIn("post", paths["/api/extract"])
        self.assertIn("get", paths["/api/stream"])
        self.assertIn("post", paths["/api/channel"])
        self.assertIn("post", paths["/api/zip"])
        self.assertIn("get", paths["/api/zip"])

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
        self.assertEqual(
            result["formats"][0]["download_url"],
            result["formats"][0]["stream_url"],
        )
        validated = ExtractResponse.model_validate(result)
        self.assertEqual(validated.user.username, "demo-author")
        token = result["formats"][0]["download_url"].split("t=", 1)[1]
        self.assertEqual(stream_target(token)["url"], "https://example.com/video.mp4")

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

    def test_streaming_zip_is_a_valid_zip_without_temp_files(self):
        response = io.BytesIO(b"video-bytes")
        response.headers = {"Content-Length": str(len(b"video-bytes"))}
        with patch("core.lightweight_api._extract_raw", return_value=VIDEO_INFO), patch(
            "core.lightweight_api._remote_response", return_value=response
        ):
            token = create_zip_token(
                ["https://example.com/watch/1"], "best", "https://api.example"
            )["token"]
            archive = b"".join(iter_streaming_zip(token))

        with zipfile.ZipFile(io.BytesIO(archive)) as opened:
            names = opened.namelist()
            self.assertEqual(len(names), 1)
            self.assertEqual(opened.read(names[0]), b"video-bytes")

    def test_token_kind_isolated(self):
        store = ExpiringTokenStore(redis_url="")
        token = store.issue("stream", {"url": "https://example.com"}, ttl_seconds=60)
        self.assertEqual(store.get(token, "stream")["url"], "https://example.com")
        with self.assertRaises(ValueError):
            store.get(token, "zip")

    def test_token_use_is_limited_without_breaking_range_retries(self):
        store = ExpiringTokenStore(redis_url="")
        token = store.issue("stream", {"url": "https://example.com"}, ttl_seconds=60)
        self.assertEqual(store.reserve_use(token, "stream", 2)["url"], "https://example.com")
        self.assertEqual(store.reserve_use(token, "stream", 2)["url"], "https://example.com")
        with self.assertRaises(ValueError):
            store.reserve_use(token, "stream", 2)

    def test_zip_without_content_length_returns_error_manifest(self):
        response = io.BytesIO(b"unknown-size")
        response.headers = {}
        with patch("core.lightweight_api._extract_raw", return_value=VIDEO_INFO), patch(
            "core.lightweight_api._remote_response", return_value=response
        ):
            token = create_zip_token(
                ["https://example.com/watch/1"], "best", "https://api.example"
            )["token"]
            archive = b"".join(iter_streaming_zip(token))

        with zipfile.ZipFile(io.BytesIO(archive)) as opened:
            self.assertEqual(opened.namelist(), ["gendownload-errors.txt"])
            self.assertIn("Content-Length", opened.read("gendownload-errors.txt").decode("utf-8"))

    def test_zip_rejects_early_upstream_eof_instead_of_finalizing_partial_video(self):
        response = io.BytesIO(b"short")
        response.headers = {"Content-Length": "10"}
        with patch("core.lightweight_api._extract_raw", return_value=VIDEO_INFO), patch(
            "core.lightweight_api._remote_response", return_value=response
        ):
            token = create_zip_token(
                ["https://example.com/watch/1"], "best", "https://api.example"
            )["token"]
            with self.assertRaises(Exception):
                b"".join(iter_streaming_zip(token))

    def test_stream_proxy_forwards_range_and_returns_attachment(self):
        store = ExpiringTokenStore(redis_url="")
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
        self.assertIn("attachment;", headers["Content-Disposition"])
        self.assertEqual(streamed, b"data")


if __name__ == "__main__":
    unittest.main()
