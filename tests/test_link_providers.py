import json
import time
import unittest
from unittest.mock import Mock, patch

from core.link_providers import (
    BaseLinkProvider,
    LinkProviderError,
    LinkProviderRegistry,
    SssTikLinkProvider,
    TikWmLinkProvider,
)


class FakeProvider(BaseLinkProvider):
    platform = "fake"

    def __init__(self, name: str, matches: bool, result=None, error: str = "") -> None:
        self.name = name
        self.matches = matches
        self.result = result
        self.error = error
        self.calls = []

    def can_handle(self, url: str) -> bool:
        return self.matches

    def extract(self, url: str) -> dict:
        self.calls.append(url)
        if self.error:
            raise LinkProviderError(self.error)
        return dict(self.result or {})


class DelayedProvider(FakeProvider):
    parallel_group = "test-race"

    def __init__(self, *args, delay: float, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.delay = delay

    def extract(self, url: str) -> dict:
        time.sleep(self.delay)
        return super().extract(url)


class LinkProviderRegistryTests(unittest.TestCase):
    def test_ssstik_maps_html_to_tiktok_metadata_and_formats(self):
        response = Mock()
        response.read.return_value = b'''<html><p class="maintext">Caption #demo @friend</p><a href="https://tikcdn.io/video.mp4" class="pure-button download_link without_watermark">Download</a></html>'''
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = response

        with patch(
            "core.link_providers.validate_public_http_url",
            side_effect=lambda value, **_: value,
        ), patch("core.link_providers.build_opener", return_value=opener):
            result = SssTikLinkProvider().extract(
                "https://www.tiktok.com/@creator/video/7597879142901697799"
            )

        self.assertEqual(result["_link_provider"], "ssstik")
        self.assertEqual(result["id"], "7597879142901697799")
        self.assertEqual(result["caption"], "Caption #demo @friend")
        self.assertEqual(result["_user"]["username"], "creator")
        self.assertEqual(result["formats"][0]["url"], "https://tikcdn.io/video.mp4")

    def test_tikwm_maps_response_to_direct_video_format(self):
        payload = {
            "code": 0,
            "data": {
                "id": "123",
                "title": "Demo",
                "play": "https://cdn.example.com/no-watermark.mp4",
                "music": "https://cdn.example.com/audio.mp3",
                "play_count": 1000,
                "digg_count": 100,
                "comment_count": 10,
                "share_count": 5,
                "collect_count": 3,
                "hashtags": [{"name": "demo"}],
                "author": {
                    "id": "user-123",
                    "nickname": "Creator",
                    "unique_id": "creator",
                    "avatar": "https://cdn.example.com/avatar.jpg",
                },
            },
        }
        response = Mock()
        response.read.return_value = json.dumps(payload).encode("utf-8")
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = response

        with patch(
            "core.link_providers.validate_public_http_url",
            side_effect=lambda value, **_: value,
        ), patch("core.link_providers.build_opener", return_value=opener):
            result = TikWmLinkProvider().extract(
                "https://www.tiktok.com/@creator/video/123"
            )

        self.assertEqual(result["extractor_key"], "TikTok")
        self.assertEqual(result["_link_provider"], "tikwm")
        self.assertEqual(result["formats"][0]["url"], "https://cdn.example.com/no-watermark.mp4")
        self.assertNotEqual(result["formats"][0]["vcodec"], "none")
        self.assertEqual(result["_user"]["username"], "creator")
        self.assertEqual(result["like_count"], 100)
        self.assertEqual(result["hashtags"], [{"name": "demo"}])

    def test_uses_platform_provider_before_generic_fallback(self):
        tiktok = FakeProvider(
            "tiktok-api",
            True,
            {"formats": [{"url": "https://cdn.example.com/tiktok.mp4"}]},
        )
        generic = FakeProvider("generic", True, {"formats": []})
        registry = LinkProviderRegistry([tiktok, generic])

        result = registry.extract("https://www.tiktok.com/@demo/video/123")

        self.assertEqual(result["_link_provider"], "tiktok-api")
        self.assertEqual(len(tiktok.calls), 1)
        self.assertEqual(generic.calls, [])

    def test_falls_back_when_platform_provider_fails(self):
        tiktok = FakeProvider("tiktok-api", True, error="upstream unavailable")
        generic = FakeProvider(
            "yt-dlp",
            True,
            {"formats": [{"url": "https://cdn.example.com/fallback.mp4"}]},
        )
        registry = LinkProviderRegistry([tiktok, generic])

        result = registry.extract("https://www.tiktok.com/@demo/video/123")

        self.assertEqual(result["_link_provider"], "yt-dlp")
        self.assertEqual(len(tiktok.calls), 1)
        self.assertEqual(len(generic.calls), 1)

    def test_parallel_provider_group_returns_first_success(self):
        slow = DelayedProvider(
            "slow",
            True,
            {"formats": [{"url": "https://cdn.example.com/slow.mp4"}]},
            delay=0.3,
        )
        fast = DelayedProvider(
            "fast",
            True,
            {"formats": [{"url": "https://cdn.example.com/fast.mp4"}]},
            delay=0.01,
        )
        registry = LinkProviderRegistry([slow, fast])

        started = time.monotonic()
        result = registry.extract("https://www.tiktok.com/@demo/video/123")
        elapsed = time.monotonic() - started

        self.assertEqual(result["_link_provider"], "fast")
        self.assertLess(elapsed, 0.2)


if __name__ == "__main__":
    unittest.main()
