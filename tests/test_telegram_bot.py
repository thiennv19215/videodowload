import unittest
from unittest.mock import MagicMock, patch

from core.telegram_bot import TelegramBotService


class TelegramBotTests(unittest.TestCase):
    def setUp(self):
        self.bot = TelegramBotService()
        self.bot.token = "123456:FAKE_TOKEN"
        self.bot.api_base = "https://api.telegram.org/bot123456:FAKE_TOKEN"

    def test_bot_disabled_when_empty_token(self):
        bot = TelegramBotService()
        bot.token = ""
        self.assertFalse(bot.is_enabled)

    @patch("requests.post")
    def test_send_message(self, mock_post):
        mock_post.return_value.json.return_value = {"ok": True, "result": {"message_id": 99}}
        res = self.bot.send_message(chat_id=123, text="Hello")
        self.assertTrue(res.get("ok"))
        mock_post.assert_called_once()

    @patch.object(TelegramBotService, "send_message")
    def test_handle_start_command(self, mock_send):
        message = {
            "message_id": 1,
            "chat": {"id": 1001},
            "text": "/start",
        }
        self.bot.handle_message(message)
        mock_send.assert_called_once()
        args, kwargs = mock_send.call_args
        self.assertIn("Chào mừng", args[1])

    @patch.object(TelegramBotService, "send_video_url")
    @patch.object(TelegramBotService, "send_message")
    @patch.object(TelegramBotService, "_api_call")
    @patch("core.telegram_bot.extract_video")
    def test_handle_video_url(self, mock_extract, mock_api_call, mock_send_msg, mock_send_video):
        mock_extract.return_value = {
            "title": "Funny Video",
            "uploader": "TikToker",
            "platform": "tiktok",
            "duration": 15,
            "download_url": "https://download.meohd.io.vn/v1/stream?t=abc",
        }
        mock_send_video.return_value = {"ok": True}
        message = {
            "message_id": 2,
            "chat": {"id": 1001},
            "text": "https://vt.tiktok.com/ZSjR1y1vK/",
        }
        self.bot.handle_message(message)
        self.assertEqual(mock_extract.call_args[0][0], "https://vt.tiktok.com/ZSjR1y1vK/")
        mock_send_video.assert_called_once()


if __name__ == "__main__":
    unittest.main()
