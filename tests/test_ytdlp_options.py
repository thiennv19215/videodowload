import os
import tempfile
import unittest
from unittest.mock import patch

from core.ytdlp_options import apply_ytdlp_access_options, ytdlp_access_snapshot
from yt_dlp.networking.impersonate import ImpersonateTarget


class YtDlpOptionsTests(unittest.TestCase):
    def test_tiktok_uses_browser_impersonation_by_default(self):
        with patch.dict(os.environ, {"TIKTOK_IMPERSONATE": "chrome"}, clear=False):
            options = apply_ytdlp_access_options(
                {},
                "https://www.tiktok.com/@demo/video/123",
            )

        self.assertEqual(options["impersonate"], ImpersonateTarget.from_str("chrome"))

    def test_youtube_uses_proxy_and_youtube_specific_cookie_file(self):
        with tempfile.NamedTemporaryFile() as cookie_file, patch.dict(
            os.environ,
            {
                "YTDLP_PROXY": "socks5://proxy.example:1080",
                "YOUTUBE_COOKIES_FILE": cookie_file.name,
                "YTDLP_COOKIES_FILE": "",
            },
            clear=False,
        ):
            options = apply_ytdlp_access_options(
                {},
                "https://www.youtube.com/watch?v=demo",
            )
            snapshot = ytdlp_access_snapshot()

        self.assertEqual(options["proxy"], "socks5://proxy.example:1080")
        self.assertEqual(options["cookiefile"], cookie_file.name)
        self.assertTrue(snapshot["proxy_configured"])
        self.assertTrue(snapshot["youtube_cookies_available"])

    def test_missing_cookie_file_is_not_passed_to_ytdlp(self):
        with patch.dict(
            os.environ,
            {
                "YTDLP_PROXY": "",
                "YOUTUBE_COOKIES_FILE": "missing-cookies.txt",
                "YTDLP_COOKIES_FILE": "",
            },
            clear=False,
        ):
            options = apply_ytdlp_access_options(
                {},
                "https://www.youtube.com/watch?v=demo",
            )

        self.assertNotIn("proxy", options)
        self.assertNotIn("cookiefile", options)


if __name__ == "__main__":
    unittest.main()
