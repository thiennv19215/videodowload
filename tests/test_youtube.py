import unittest

from platforms.youtube import YouTubeDownloader, extract_youtube_video_id


class YouTubeDownloaderTests(unittest.TestCase):
    def test_extracts_video_id_from_supported_url_shapes(self):
        cases = {
            "https://www.youtube.com/watch?v=abc_123-xyz": "abc_123-xyz",
            "https://youtu.be/abc_123-xyz?t=2": "abc_123-xyz",
            "https://www.youtube.com/shorts/abc_123-xyz": "abc_123-xyz",
            "https://www.youtube.com/live/abc_123-xyz": "abc_123-xyz",
            "https://www.youtube-nocookie.com/embed/abc_123-xyz": "abc_123-xyz",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(extract_youtube_video_id(url), expected)

    def test_rejects_spoofed_youtube_hostname(self):
        downloader = YouTubeDownloader()
        self.assertFalse(downloader.can_handle("https://example.com/?next=youtube.com"))
        self.assertFalse(downloader.can_handle("https://youtube.com.example.com/video"))


if __name__ == "__main__":
    unittest.main()
