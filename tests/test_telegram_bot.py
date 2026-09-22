import io
import os
import unittest
from unittest.mock import patch

from core.telegram_bot import (
    TelegramBotService,
    _collect_stream_bytes,
    _telegram_upload_limit_bytes,
)


class TelegramBotTests(unittest.TestCase):
    def setUp(self):
        self.admin_env = patch.dict(
            os.environ,
            {"TELEGRAM_ADMIN_IDS": "1001"},
            clear=False,
        )
        self.admin_env.start()
        self.addCleanup(self.admin_env.stop)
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
        args, _kwargs = mock_send.call_args
        self.assertIn("Chào mừng", args[1])

    @patch.object(TelegramBotService, "send_video_file")
    @patch.object(TelegramBotService, "send_video_url")
    @patch.object(TelegramBotService, "send_message")
    @patch.object(TelegramBotService, "_api_call")
    @patch("core.telegram_bot.open_stream_proxy")
    @patch("core.telegram_bot.extract_video")
    def test_handle_video_uses_direct_url_first(
        self,
        mock_extract,
        mock_open_stream,
        mock_api_call,
        mock_send_msg,
        mock_send_url,
        mock_send_file,
    ):
        mock_extract.return_value = {
            "title": "Funny Video",
            "author": "TikToker",
            "user": {"display_name": "TikToker", "username": "creator"},
            "platform": "tiktok",
            "duration": 15,
            "download_url": "https://download.meohd.io.vn/v1/stream?t=abc",
        }
        upstream = io.BytesIO(b"video-bytes")
        upstream.headers = {}
        mock_open_stream.return_value = (upstream, 200, {})
        mock_send_url.return_value = {"ok": True}

        self.bot.handle_message(
            {
                "message_id": 2,
                "chat": {"id": 1001},
                "from": {"id": 1001},
                "text": "https://www.tiktok.com/@creator/video/123",
            }
        )

        mock_extract.assert_called_once()
        mock_send_url.assert_called_once()
        mock_send_file.assert_not_called()
        caption = mock_send_url.call_args.kwargs["caption"]
        self.assertIn("TikToker (@creator)", caption)
        self.assertIn("Thời lượng:</b> 15s", caption)
        self.assertTrue(mock_api_call.called)

    def test_admin_access_fails_closed_without_configured_ids(self):
        with patch.dict(os.environ, {"TELEGRAM_ADMIN_IDS": ""}, clear=False):
            self.assertFalse(self.bot._is_admin(1001, {"id": 1001}))

    @patch.object(TelegramBotService, "send_message")
    def test_non_admin_cannot_issue_api_key(self, mock_send):
        message = {
            "message_id": 3,
            "chat": {"id": 2002},
            "from": {"id": 2002},
            "text": "/genkey unauthorized",
        }
        with patch("core.telegram_bot.dynamic_api_key_store.issue") as mock_issue:
            self.bot.handle_message(message)
        mock_issue.assert_not_called()
        self.assertIn("không có quyền", mock_send.call_args.args[1])

    def test_collect_stream_bytes_enforces_actual_size(self):
        self.assertEqual(_collect_stream_bytes([b"ab", b"cd"], 4), b"abcd")
        with self.assertRaises(ValueError):
            _collect_stream_bytes([b"abc", b"de"], 4)

    def test_telegram_upload_limit_has_a_50_mb_hard_ceiling(self):
        with patch.dict(os.environ, {"TELEGRAM_MAX_UPLOAD_MB": "500"}, clear=False):
            self.assertEqual(_telegram_upload_limit_bytes(), 50 * 1024 * 1024)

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
