import unittest
from urllib.error import HTTPError
from unittest.mock import Mock, patch

from core.link_providers import SssTikLinkProvider
from core.providers.base import ProviderError
from core.providers.registry import ProviderRegistry
from core.service import classify_extract_error


class TransientTikTokTests(unittest.TestCase):
    def setUp(self):
        SssTikLinkProvider._ssstik_unavailable_until = 0.0

    def test_provider_stops_retrying_after_ssstik_403(self):
        opener = Mock()
        opener.open.side_effect = HTTPError(
            "https://ssstik.io/abc?url=dl", 403, "Forbidden", {}, None
        )

        with (
            patch(
                "core.providers.tiktok.validate_public_http_url",
                side_effect=lambda value, **_: value,
            ),
            patch("core.providers.tiktok.build_opener", return_value=opener),
            patch("core.providers.tiktok.time.sleep") as sleep,
            patch.object(SssTikLinkProvider, "_ssstik_unavailable_until", 0.0),
        ):
            with self.assertRaisesRegex(ProviderError, "TikTok upstream"):
                SssTikLinkProvider().extract(
                    "https://www.tiktok.com/@creator/video/7597879142901697799"
                )

        sleep.assert_not_called()
        self.assertEqual(opener.open.call_count, 1)

    def test_provider_retries_empty_upstream_response(self):
        empty = Mock()
        empty.read.return_value = b"<html>not ready</html>"
        empty.__enter__ = Mock(return_value=empty)
        empty.__exit__ = Mock(return_value=False)
        ready = Mock()
        ready.read.return_value = b'''<a href="https://tikcdn.io/video.mp4" class="download_link">Download</a>'''
        ready.__enter__ = Mock(return_value=ready)
        ready.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.side_effect = [empty, ready]

        with (
            patch(
                "core.providers.tiktok.validate_public_http_url",
                side_effect=lambda value, **_: value,
            ),
            patch("core.providers.tiktok.build_opener", return_value=opener),
            patch("core.providers.tiktok.time.sleep") as sleep,
            patch.dict(
                "os.environ",
                {"TIKTOK_PROVIDER_RETRY_DELAYS_SECONDS": "2,5,10"},
                clear=False,
            ),
        ):
            result = SssTikLinkProvider().extract(
                "https://www.tiktok.com/@creator/video/7597879142901697799"
            )

        self.assertEqual(result["formats"][0]["url"], "https://tikcdn.io/video.mp4")
        sleep.assert_called_once_with(2.0)

    def test_registry_preserves_provider_failure_reason(self):
        provider = Mock()
        provider.name = "tiktok"
        provider.parallel_group = None
        provider.can_handle.return_value = True
        provider.extract.side_effect = ProviderError("upstream tạm thời")
        registry = ProviderRegistry([provider])

        with self.assertRaisesRegex(ProviderError, "upstream tạm thời"):
            registry.extract("https://www.tiktok.com/@creator/video/123")

    def test_unexpected_tiktok_response_is_503_not_404(self):
        error = classify_extract_error(
            ProviderError("Unexpected response from webpage request")
        )
        self.assertEqual(error.status_code, 503)
        self.assertEqual(error.code, "upstream_temporarily_unavailable")


if __name__ == "__main__":
    unittest.main()
