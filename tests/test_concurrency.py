import concurrent.futures
import os
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from core.lightweight_api import (
    acquire_stream_slot,
    release_stream_slot,
)


class ConcurrencyBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_20_concurrent_stream_slots_acquired_and_released(self):
        """Kiểm tra hệ thống cấp phát đồng thời 20 slot stream mà không bị 503."""
        acquired_slots = []

        def _worker(worker_id: int):
            got = acquire_stream_slot()
            if got:
                acquired_slots.append(worker_id)
                time.sleep(0.05)
                release_stream_slot()
            return got

        with concurrent.futures.ThreadPoolExecutor(max_workers=20) as executor:
            futures = [executor.submit(_worker, i) for i in range(20)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        self.assertEqual(len(results), 20)
        self.assertTrue(all(results), "Tất cả 20 slot stream phải được cấp phát thành công")
        self.assertEqual(len(acquired_slots), 20)

    def test_20_concurrent_extract_requests(self):
        """Kiểm tra bóc tách 20 video cùng một lúc qua API /v1/tiktok/download."""
        fake_result = {
            "video_id": "12345",
            "webpage_url": "https://www.tiktok.com/@user/video/12345",
            "title": "Video Sample",
            "caption": "Demo",
            "description": "Demo",
            "content": "Demo",
            "hashtags": [],
            "mentions": [],
            "tags": [],
            "user": {},
            "thumbnail": None,
            "duration": 30,
            "published_at": None,
            "source": "tiktok",
            "platform": "tiktok",
            "provider": "tikwm",
            "author": "",
            "views": None,
            "engagement": {},
            "download_url": "http://testserver/v1/stream?t=fake-token",
            "stream_url": "http://testserver/v1/stream?t=fake-token",
            "formats": [
                {
                    "label": "1080p",
                    "type": "video",
                    "ext": "mp4",
                    "filesize": None,
                    "download_url": "http://testserver/v1/stream?t=fake-token",
                    "stream_url": "http://testserver/v1/stream?t=fake-token",
                    "format_id": "1080p",
                    "height": 1080,
                    "has_video": True,
                    "has_audio": True,
                }
            ],
        }

        def _call_extract(index: int):
            url = f"https://www.tiktok.com/@creator/video/{1000000000000000 + index}"
            return self.client.post(
                "/v1/tiktok/download",
                json={"url": url},
                headers={"X-API-Key": "test-api-key"},
            )

        with patch.dict(
            os.environ,
            {"API_KEY": "test-api-key"},
            clear=False,
        ), patch("main.extract_video", return_value=fake_result), concurrent.futures.ThreadPoolExecutor(
            max_workers=20
        ) as executor:
            futures = [executor.submit(_call_extract, i) for i in range(20)]
            responses = [f.result() for f in concurrent.futures.as_completed(futures)]

        self.assertEqual(len(responses), 20)
        status_codes = [r.status_code for r in responses]
        self.assertTrue(all(code == 200 for code in status_codes), f"Tất cả 20 request phải trả về 200, thực tế: {status_codes}")


if __name__ == "__main__":
    unittest.main()
