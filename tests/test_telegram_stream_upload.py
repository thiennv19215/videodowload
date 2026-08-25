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
            "download_url": "https://download.example/v1/stream?t=stream-token",
        }

        with (
            patch("core.telegram_bot.extract_video", return_value=metadata),
            patch(
                "core.telegram_bot.open_stream_proxy",
                return_value=(upstream, 200, {}),
            ),
            patch.object(bot, "send_video_url", return_value={"ok": False}),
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
        self.assertEqual(upload.call_args.kwargs["video_bytes"], b"video-bytes")
        self.assertEqual(send_message.call_count, 1)


if __name__ == "__main__":
    unittest.main()
