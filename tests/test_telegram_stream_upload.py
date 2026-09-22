import io
import unittest
from unittest.mock import patch

from core.telegram_bot import TelegramBotService


class TelegramStreamUploadTests(unittest.TestCase):
    def test_uploads_stream_when_content_length_is_missing(self):
        bot = TelegramBotService()
        bot.token = "123456:FAKE_TOKEN"
        bot.api_base = "https://api.telegram.org/bot123456:FAKE_TOKEN"
        upstream = io.BytesIO(b"video-bytes")
        upstream.headers = {}

        metadata = {
            "title": "Video",
            "platform": "tiktok",
            "video_id": "123",
            "author": "Nguyen Thien",
            "user": {
                "display_name": "Nguyen Thien",
                "username": "nguyenthien",
            },
            "download_url": "https://download.example/v1/stream?t=stream-token",
        }

        with (
            patch.dict("os.environ", {"TELEGRAM_DIRECT_URL": "false"}),
            patch("core.telegram_bot.extract_video", return_value=metadata),
            patch(
                "core.telegram_bot.open_stream_proxy",
                return_value=(upstream, 200, {}),
            ),
            patch.object(bot, "send_video_url") as send_url,
            patch.object(bot, "send_video_file", return_value={"ok": True}) as upload,
            patch.object(
                bot,
                "send_message",
                return_value={"ok": True, "result": {"message_id": 99}},
            ) as send_message,
            patch.object(bot, "_api_call", return_value={"ok": True}),
        ):
            bot.handle_message(
                {
                    "message_id": 1,
                    "chat": {"id": 1001},
                    "from": {"id": 1001},
                    "text": "https://www.tiktok.com/@creator/video/123",
                }
            )

        upload.assert_called_once()
        send_url.assert_not_called()
        self.assertEqual(upload.call_args.kwargs["video_bytes"], b"video-bytes")
        self.assertIn(
            "Nguyen Thien (@nguyenthien)",
            upload.call_args.kwargs["caption"],
        )
        self.assertEqual(send_message.call_count, 1)

    def test_reports_upload_error_without_sending_a_download_link(self):
        bot = TelegramBotService()
        bot.token = "123456:FAKE_TOKEN"
        upstream = io.BytesIO(b"video-bytes")
        upstream.headers = {}
        metadata = {
            "title": "Video",
            "platform": "tiktok",
            "download_url": "https://download.example/v1/stream?t=stream-token",
        }

        with (
            patch("core.telegram_bot.extract_video", return_value=metadata),
            patch(
                "core.telegram_bot.open_stream_proxy",
                return_value=(upstream, 200, {}),
            ),
            patch.object(bot, "send_video_url") as send_url,
            patch.object(
                bot,
                "send_video_file",
                return_value={"ok": False, "description": "upload failed"},
            ),
            patch.object(
                bot,
                "send_message",
                return_value={"ok": True, "result": {"message_id": 99}},
            ) as send_message,
            patch.object(bot, "_api_call", return_value={"ok": True}),
        ):
            send_url.return_value = {"ok": False, "description": "direct URL failed"}
            bot.handle_message(
                {
                    "message_id": 2,
                    "chat": {"id": 1001},
                    "from": {"id": 1001},
                    "text": "https://www.tiktok.com/@creator/video/123",
                }
            )

        send_url.assert_called_once()
        self.assertEqual(send_message.call_count, 2)
        error_call = send_message.call_args_list[-1]
        self.assertIn("Không thể tải video", error_call.args[1])
        self.assertNotIn("reply_markup", error_call.kwargs)


if __name__ == "__main__":
    unittest.main()
