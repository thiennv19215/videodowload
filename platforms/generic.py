import os
import time
from typing import Optional

from core.base import BaseDownloader
from core.models import DownloadResult
from core.ytdlp_runner import check_video_stream, format_attempts, run_ytdlp_download


class GenericDownloader(BaseDownloader):
    """
    Bộ tải dự phòng tổng quát cho tất cả các nền tảng khác
    (YouTube, Instagram, Twitter/X, Pinterest, Vimeo...) sử dụng yt-dlp.
    """
    platform_name: str = "generic"

    def can_handle(self, url: str) -> bool:
        # Luôn chấp nhận mọi URL có dạng http/https
        raw = str(url or "").strip().lower()
        return raw.startswith("http://") or raw.startswith("https://")

    def download(
        self,
        url: str,
        dest_dir: str = "./downloads",
        custom_filename: Optional[str] = None,
        *,
        prefer_single_file: bool = False,
        **kwargs,
    ) -> DownloadResult:
        os.makedirs(dest_dir, exist_ok=True)
        res_id = str(int(time.time() * 1000))
        filename = custom_filename or f"video_{res_id}.mp4"
        save_path = os.path.join(dest_dir, filename)

        try:
            for format_selector, merge_format in format_attempts(prefer_single_file):
                if os.path.exists(save_path):
                    try:
                        os.remove(save_path)
                    except OSError:
                        pass

                result = run_ytdlp_download(
                    url,
                    save_path,
                    format_selector=format_selector,
                    merge_output_format=merge_format,
                )
                if result.succeeded and check_video_stream(save_path):
                    return DownloadResult(
                        success=True,
                        platform="generic",
                        video_id=res_id,
                        file_path=os.path.abspath(save_path),
                        engine="yt-dlp-generic",
                    )
        except Exception as exc:
            return DownloadResult(success=False, platform="generic", video_id=res_id, error=str(exc))

        return DownloadResult(
            success=False,
            platform="generic",
            video_id=res_id,
            error="Không thể tải video từ URL này bằng bộ xử lý tổng quát.",
        )
