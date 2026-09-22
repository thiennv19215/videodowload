import unittest
from concurrent.futures import Future
from unittest.mock import Mock, patch

from core.link_providers import BaseLinkProvider, LinkProviderError, LinkProviderRegistry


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


class LinkProviderRegistryTests(unittest.TestCase):
    def test_uses_platform_provider_before_generic_fallback(self):
        native = FakeProvider("tiktok-native", True, {"formats": [{"url": "https://cdn.example/tiktok.mp4"}]})
        generic = FakeProvider("generic", True, {"formats": []})
        result = LinkProviderRegistry([native, generic]).extract("https://www.tiktok.com/@demo/video/123")
        self.assertEqual(result["_link_provider"], "tiktok-native")
        self.assertEqual(generic.calls, [])

    def test_falls_back_when_platform_provider_fails(self):
        native = FakeProvider("tiktok-native", True, error="upstream unavailable")
        generic = FakeProvider("yt-dlp", True, {"formats": [{"url": "https://cdn.example/fallback.mp4"}]})
        result = LinkProviderRegistry([native, generic]).extract("https://www.tiktok.com/@demo/video/123")
        self.assertEqual(result["_link_provider"], "yt-dlp")

    def test_parallel_provider_group_returns_first_success(self):
        slow = FakeProvider("slow", True, {"formats": [{"url": "https://cdn.example/slow.mp4"}]})
        fast = FakeProvider("fast", True, {"formats": [{"url": "https://cdn.example/fast.mp4"}]})
        slow.parallel_group = fast.parallel_group = "test-race"
        slow_future = Future()
        fast_future = Future()
        fast_future.set_result({"formats": [{"url": "https://cdn.example/fast.mp4"}]})
        with patch("core.providers.registry._provider_executor.submit", side_effect=[slow_future, fast_future]), patch(
            "core.providers.registry.as_completed", return_value=iter([fast_future])
        ):
            result = LinkProviderRegistry([slow, fast]).extract("https://www.tiktok.com/@demo/video/123")
        self.assertEqual(result["formats"][0]["url"], "https://cdn.example/fast.mp4")
        self.assertTrue(slow_future.cancelled())


if __name__ == "__main__":
    unittest.main()
