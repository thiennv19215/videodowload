import tempfile
import unittest
from unittest.mock import patch

from core.base import BaseDownloader
from core.models import DownloadResult
from core.registry import DownloaderManager


class FakeDownloader(BaseDownloader):
    platform_name = "fake"

    def can_handle(self, url: str) -> bool:
        return True

    def download(self, url: str, dest_dir: str = "./downloads", custom_filename=None, **kwargs):
        return DownloadResult(
            success=True,
            platform=self.platform_name,
            video_id=url.rsplit("/", 1)[-1],
            file_path="unused.mp4",
            engine="fake",
        )


class RegistryTests(unittest.TestCase):
    def test_platform_routing_covers_expected_services(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manager = DownloaderManager(default_dest_dir=temp_dir)
            cases = {
                "https://www.tiktok.com/@shop/video/123": "tiktok",
                "https://www.douyin.com/video/123": "douyin",
                "https://www.facebook.com/reel/123": "facebook",
                "https://www.youtube.com/watch?v=abc123": "youtube",
                "https://youtu.be/abc123": "youtube",
                "https://www.youtube.com/shorts/abc123": "youtube",
                "https://example.com/?next=tiktok.com": "generic",
            }
            for url, expected in cases.items():
                with self.subTest(url=url):
                    self.assertEqual(manager.get_provider_for_url(url).platform_name, expected)

    def test_batch_contract_uses_downloaded_key(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            manager = DownloaderManager(default_dest_dir=temp_dir)
            manager.providers = [FakeDownloader()]
            with patch("core.registry.validate_public_http_url", side_effect=lambda value, **_: value):
                result = manager.download_batch(
                    ["https://example.com/1", "https://example.com/2"],
                    max_workers=2,
                )

            self.assertTrue(result["success"])
            self.assertEqual(result["total_downloaded"], 2)
            self.assertEqual(len(result["downloaded"]), 2)
            self.assertNotIn("results", result)


if __name__ == "__main__":
    unittest.main()
