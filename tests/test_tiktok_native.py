import unittest
from unittest.mock import Mock, patch

from core.providers.tiktok_native import TikTokNativeProvider, _find_item, _player_media_urls, _urls


class TikTokNativeProviderTests(unittest.TestCase):
    def test_parser_keeps_play_and_download_mirrors(self):
        item = {
            "video": {
                "playAddr": {"urlList": ["https://v16.tiktokcdn.com/a.mp4"]},
                "downloadAddr": "https://v16.tiktokcdn.com/b.mp4",
            }
        }
        self.assertEqual(_urls(item["video"]["playAddr"]), ["https://v16.tiktokcdn.com/a.mp4"])
        self.assertEqual(_find_item({"itemInfo": {"itemStruct": item}}), item)

    def test_extract_uses_native_api_response(self):
        item = {
            "id": "6718335390845095173",
            "desc": "native caption",
            "author": {"uniqueId": "creator", "nickname": "Creator"},
            "video": {
                "playAddr": {"urlList": ["https://v16.tiktokcdn.com/a.mp4"]},
                "downloadAddr": "https://v16.tiktokcdn.com/b.mp4",
            },
            "stats": {"playCount": 12},
        }
        with patch.object(TikTokNativeProvider, "_canonical", return_value="https://www.tiktok.com/@creator/video/6718335390845095173"), patch.object(
            TikTokNativeProvider, "_request_item", return_value=item
        ):
            result = TikTokNativeProvider().extract("https://vt.tiktok.com/example")

        self.assertEqual(result["_link_provider"], "tiktok-native")
        self.assertEqual(result["id"], "6718335390845095173")
        self.assertEqual([item["url"] for item in result["formats"]], [
            "https://v16.tiktokcdn.com/a.mp4",
            "https://v16.tiktokcdn.com/b.mp4",
        ])

    def test_player_caption_redirect_becomes_full_mp4(self):
        url = (
            "https://www.tiktok.com/aweme/v1/play/?format=webvtt&video_id="
            "v14044g50000d62u45fog65s4ssbugug&signaturev3=abc"
        )
        result = _player_media_urls({"video_info": {"cla_info": {"caption_infos": [{"url_list": [url]}]}}})
        self.assertEqual(len(result), 1)
        self.assertIn("format=mp4", result[0])
        self.assertIn("source=SmartPlayer", result[0])
        self.assertIn("video_id=v14044g50000d62u45fog65s4ssbugug", result[0])


if __name__ == "__main__":
    unittest.main()
