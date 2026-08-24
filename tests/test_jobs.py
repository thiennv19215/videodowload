import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from core.jobs import cancel_download_job, queue_name_for_url, serialize_job
from core.models import DownloadJobRequest
from core.tasks import download_video_job


class JobTests(unittest.TestCase):
    def test_worker_job_extracts_direct_links_without_downloading(self):
        extracted = {
            "title": "Stream",
            "formats": [
                {
                    "download_url": "https://api.example/api/stream?t=token",
                    "stream_url": "https://api.example/api/stream?t=token",
                }
            ],
        }
        with patch("core.tasks.extract_video", return_value=extracted), patch(
            "core.tasks._set_job_stage"
        ):
            result = download_video_job(url="https://www.youtube.com/watch?v=abc123")
        self.assertTrue(result["success"])
        self.assertEqual(
            result["formats"][0]["download_url"],
            "https://api.example/api/stream?t=token",
        )
        self.assertNotIn("file_path", result)

    def test_routes_jobs_to_platform_specific_queues(self):
        cases = {
            "https://www.tiktok.com/@shop/video/123": "tiktok",
            "https://www.youtube.com/watch?v=abc123": "youtube",
            "https://www.facebook.com/reel/123": "facebook",
            "https://www.douyin.com/video/123": "douyin",
            "https://vimeo.com/123": "generic",
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(queue_name_for_url(url), expected)

    def test_serializes_completed_job_result(self):
        now = datetime.now(timezone.utc)
        job = Mock()
        job.id = "download-123"
        job.get_status.return_value = SimpleNamespace(value="finished")
        job.meta = {"platform": "youtube", "stage": "completed"}
        job.created_at = now
        job.started_at = now
        job.ended_at = now
        job.result = {"download_url": "https://cdn.example.com/video.mp4"}

        result = serialize_job(job)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["platform"], "youtube")
        self.assertEqual(
            result["result"]["download_url"],
            "https://cdn.example.com/video.mp4",
        )

    def test_job_request_rejects_internal_url(self):
        with self.assertRaises(ValueError):
            DownloadJobRequest(url="http://127.0.0.1/video")

    def test_create_job_endpoint_returns_202_contract(self):
        fake_job = Mock()
        fake_job.id = "download-123"
        request = DownloadJobRequest(url="https://www.youtube.com/watch?v=abc123")
        with patch.object(main, "enqueue_download_job", return_value=fake_job), patch.object(
            main,
            "serialize_job",
            return_value={"job_id": fake_job.id, "status": "queued"},
        ):
            result = main.create_download_job(request, None)

        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["status_url"], "/api/partner/v1/jobs/download-123")

    def test_cancel_missing_job_returns_none(self):
        connection = Mock()
        connection.ping.return_value = True
        with patch("core.jobs.get_redis_connection", return_value=connection), patch(
            "core.jobs._existing_job", return_value=None
        ):
            self.assertIsNone(cancel_download_job("download-missing"))


if __name__ == "__main__":
    unittest.main()
