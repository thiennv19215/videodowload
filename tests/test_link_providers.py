import json
import time
import unittest
from unittest.mock import Mock, patch

from core.link_providers import (
    BaseLinkProvider,
    LinkProviderError,
    LinkProviderRegistry,
    SssTikLinkProvider,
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
            "core.providers.tiktok.validate_public_http_url",
            side_effect=lambda value, **_: value,
        ), patch("core.providers.tiktok.build_opener", return_value=opener):
            result = SssTikLinkProvider().extract(
                "https://www.tiktok.com/@creator/video/7597879142901697799"
            )

        self.assertEqual(result["_link_provider"], "tiktok")
        self.assertEqual(result["id"], "7597879142901697799")
        self.assertEqual(result["caption"], "Caption #demo @friend")
        self.assertEqual(result["_user"]["username"], "creator")
        self.assertEqual(result["formats"][0]["url"], "https://tikcdn.io/video.mp4")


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

if __name__ == "__main__":
    unittest.main()

