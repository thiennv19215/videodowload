import unittest
from unittest.mock import Mock, patch

from core.link_providers import SssTikLinkProvider


class TikTokShortMetadataTests(unittest.TestCase):
    def test_resolves_short_url_for_author_metadata(self):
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


if __name__ == "__main__":
    unittest.main()
