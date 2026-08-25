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
    @patch.object(TelegramBotService, "send_message")
    def test_handle_genkey_command(self, mock_send):
        message = {
            "message_id": 3,
            "chat": {"id": 1001},
            "from": {"id": 1001, "username": "admin_user"},
            "text": "/genkey test_client 30 Test Description",
        }
        with patch("core.telegram_bot.dynamic_api_key_store.issue") as mock_issue:
            mock_issue.return_value = {
                "api_key": "vds_testsecret123",
                "key_id": "key_123",
                "client_id": "test_client",
                "description": "Test Description",
                "expires_at": "2026-09-24T00:00:00Z",
            }
            self.bot.handle_message(message)
            mock_issue.assert_called_once_with(
                client_id="test_client",
                description="Test Description",
                expires_in_days=30,
            )
        mock_send.assert_called_once()
        args, _ = mock_send.call_args
        self.assertIn("CẤP API KEY THÀNH CÔNG", args[1])
        self.assertIn("vds_testsecret123", args[1])

    @patch.object(TelegramBotService, "send_message")
    def test_handle_listkeys_command(self, mock_send):
        message = {
            "message_id": 4,
            "chat": {"id": 1001},
            "from": {"id": 1001},
            "text": "/listkeys",
        }
        with patch("core.telegram_bot.dynamic_api_key_store.list_keys") as mock_list:
            mock_list.return_value = [
                {
                    "key_id": "key_1",
                    "client_id": "client_a",
                    "key_prefix": "vds_123",
                    "expires_at": None,
                }
            ]
            self.bot.handle_message(message)
        mock_send.assert_called_once()
        args, _ = mock_send.call_args
        self.assertIn("DANH SÁCH API KEY HOẠT ĐỘNG", args[1])

    @patch.object(TelegramBotService, "send_message")
    def test_handle_revokekey_command(self, mock_send):
        message = {
            "message_id": 5,
            "chat": {"id": 1001},
            "from": {"id": 1001},
            "text": "/revokekey key_1",
        }
        with patch("core.telegram_bot.dynamic_api_key_store.revoke", return_value=True) as mock_revoke:
            self.bot.handle_message(message)
            mock_revoke.assert_called_once_with("key_1")
        mock_send.assert_called_once()
        args, _ = mock_send.call_args
        self.assertIn("Đã thu hồi thành công API key", args[1])


if __name__ == "__main__":
    unittest.main()
