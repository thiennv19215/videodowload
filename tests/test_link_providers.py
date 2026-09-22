import unittest
from concurrent.futures import Future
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

    def test_ssstik_resolves_short_url_for_author_metadata(self):
        redirect_response = Mock()
        redirect_response.geturl.return_value = (
            "https://www.tiktok.com/@nguyenthien/video/7597879142901697799"
        )
        redirect_response.__enter__ = Mock(return_value=redirect_response)
        redirect_response.__exit__ = Mock(return_value=False)

        provider_response = Mock()
        provider_response.read.return_value = b'''<html><h2>Nguyen Thien</h2><p class="maintext">Caption</p><a href="https://tikcdn.io/video.mp4" class="download_link">Download</a></html>'''
        provider_response.__enter__ = Mock(return_value=provider_response)
        provider_response.__exit__ = Mock(return_value=False)

        redirect_opener = Mock()
        redirect_opener.open.return_value = redirect_response
        provider_opener = Mock()
        provider_opener.open.return_value = provider_response

        with patch(
            "core.providers.tiktok.validate_public_http_url",
            side_effect=lambda value, **_: value,
        ), patch(
            "core.providers.tiktok.build_opener",
            side_effect=[redirect_opener, provider_opener],
        ):
            result = SssTikLinkProvider().extract("https://vt.tiktok.com/example")

        self.assertEqual(result["uploader"], "Nguyen Thien")
        self.assertEqual(result["uploader_id"], "nguyenthien")
        self.assertEqual(result["_user"]["id"], "nguyenthien")
        self.assertEqual(result["_user"]["username"], "nguyenthien")
        self.assertEqual(
            result["webpage_url"],
            "https://www.tiktok.com/@nguyenthien/video/7597879142901697799",
        )

    def test_short_url_uses_oembed_when_tiktok_redirect_is_broken(self):
        redirect_response = Mock()
        redirect_response.geturl.return_value = "https://www.tiktok.com/@/video/0"
        redirect_response.__enter__ = Mock(return_value=redirect_response)
        redirect_response.__exit__ = Mock(return_value=False)

        oembed_response = Mock()
        oembed_response.read.return_value = (
            b'{"author_unique_id":"hienngangreview95",'
            b'"embed_product_id":"7603733194134818066"}'
        )
        oembed_response.__enter__ = Mock(return_value=oembed_response)
        oembed_response.__exit__ = Mock(return_value=False)

        provider_response = Mock()
        provider_response.read.return_value = (
            b'<p class="maintext">Caption</p>'
            b'<a href="https://tikcdn.io/video.mp4" class="download_link">Download</a>'
        )
        provider_response.__enter__ = Mock(return_value=provider_response)
        provider_response.__exit__ = Mock(return_value=False)

        opener = Mock()
        opener.open.side_effect = [redirect_response, oembed_response, provider_response]

        with patch(
            "core.providers.tiktok.validate_public_http_url",
            side_effect=lambda value, **_: value,
        ), patch("core.providers.tiktok.build_opener", return_value=opener):
            result = SssTikLinkProvider().extract("https://vt.tiktok.com/ZSqKpGaKL/p")

        self.assertEqual(
            result["webpage_url"],
            "https://www.tiktok.com/@hienngangreview95/video/7603733194134818066",
        )
        self.assertEqual(result["id"], "7603733194134818066")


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
        slow = FakeProvider(
            "slow",
            True,
            {"formats": [{"url": "https://cdn.example.com/slow.mp4"}]},
        )
        fast = FakeProvider(
            "fast",
            True,
            {"formats": [{"url": "https://cdn.example.com/fast.mp4"}]},
        )
        slow.parallel_group = "test-race"
        fast.parallel_group = "test-race"
        registry = LinkProviderRegistry([slow, fast])

        slow_future = Future()
        fast_future = Future()
        fast_future.set_result({"formats": [{"url": "https://cdn.example.com/fast.mp4"}]})
        with patch(
            "core.providers.registry._provider_executor.submit",
            side_effect=[slow_future, fast_future],
        ), patch(
            "core.providers.registry.as_completed",
            return_value=iter([fast_future]),
        ):
            result = registry.extract("https://www.tiktok.com/@demo/video/123")

        self.assertEqual(result["_link_provider"], "fast")
        self.assertTrue(slow_future.cancelled())

    @patch("yt_dlp.YoutubeDL")
    @patch(
        "core.providers.tiktok.get_random_mobile_headers",
        return_value={"User-Agent": "mobile-test"},
    )
    @patch("core.providers.tiktok.apply_ytdlp_access_options")
    def test_tiktok_channel_uses_shared_access_options(
        self,
        apply_access_options,
        mobile_headers,
        youtube_dl,
    ):
        extractor = Mock()
        extractor.extract_info.return_value = {
            "entries": [{"id": "123", "webpage_url": "https://www.tiktok.com/@demo/video/123"}],
        }
        youtube_dl.return_value.__enter__.return_value = extractor

        result = SssTikLinkProvider().extract_channel(
            "https://www.tiktok.com/@demo",
            limit=2,
        )

        self.assertEqual(result["entries"][0]["id"], "123")
        options = youtube_dl.call_args.args[0]
        self.assertEqual(options["http_headers"], {"User-Agent": "mobile-test"})
        mobile_headers.assert_called_once_with()
        apply_access_options.assert_called_once_with(options, "https://www.tiktok.com/@demo")

if __name__ == "__main__":
    unittest.main()
