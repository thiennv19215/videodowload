import os
import logging
import threading
from typing import List, Optional, Dict, Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.base import BaseDownloader
from core.models import DownloadResult
from core.security import validate_public_http_url
from platforms.tiktok import TikTokDownloader
from platforms.douyin import DouyinDownloader
from platforms.facebook import FacebookDownloader
from platforms.youtube import YouTubeDownloader
from platforms.generic import GenericDownloader


logger = logging.getLogger("video_downloader.registry")


class DownloaderManager:
    """
    Bộ điều phối tải trung tâm (Dispatcher / Registry).
    Tự động nhận diện URL và chuyển tới Platform Downloader thích hợp.
    """

    def __init__(self, default_dest_dir: str = "./downloads"):
        self.default_dest_dir = default_dest_dir
        os.makedirs(self.default_dest_dir, exist_ok=True)
        self.max_concurrent_downloads = max(
            1, int(os.getenv("MAX_CONCURRENT_DOWNLOADS", "4"))
        )
        self.queue_wait_seconds = max(
            1.0, float(os.getenv("DOWNLOAD_QUEUE_WAIT_SECONDS", "30"))
        )
        self._download_slots = threading.BoundedSemaphore(self.max_concurrent_downloads)

        # Đăng ký các nền tảng theo thứ tự ưu tiên
        self.providers: List[BaseDownloader] = [
            TikTokDownloader(),
            DouyinDownloader(),
            FacebookDownloader(),
            YouTubeDownloader(),
            GenericDownloader(),  # Luôn để cuối cùng làm fallback
        ]

    def register_provider(self, provider: BaseDownloader, priority: int = 0):
        """Cho phép đăng ký thêm nền tảng mới linh hoạt"""
        self.providers.insert(priority, provider)

    def get_provider_for_url(self, url: str) -> Optional[BaseDownloader]:
        """Tìm provider có khả năng xử lý URL này"""
        clean_url = str(url or "").strip()
        for provider in self.providers:
            if provider.can_handle(clean_url):
                return provider
        return None

    def download(
        self,
        url: str,
        dest_dir: Optional[str] = None,
        custom_filename: Optional[str] = None,
        *,
        prefer_single_file: bool = False,
        **kwargs,
    ) -> DownloadResult:
        """Tải một video đơn lẻ từ bất kỳ nền tảng nào"""
        clean_url = str(url or "").strip()
        target_dir = dest_dir or self.default_dest_dir

        try:
            clean_url = validate_public_http_url(clean_url, resolve_dns=True)
        except ValueError as exc:
            return DownloadResult(
                success=False,
                platform="unknown",
                video_id="",
                error=str(exc),
            )

        provider = self.get_provider_for_url(clean_url)
        if not provider:
            return DownloadResult(
                success=False,
                platform="unknown",
                video_id="",
                error="Không có bộ xử lý nào hỗ trợ định dạng URL này",
            )

        acquired = self._download_slots.acquire(timeout=self.queue_wait_seconds)
        if not acquired:
            return DownloadResult(
                success=False,
                platform=provider.platform_name,
                video_id="",
                error="Dịch vụ đang đạt giới hạn tải đồng thời, vui lòng thử lại",
            )
        try:
            try:
                return provider.download(
                    clean_url,
                    dest_dir=target_dir,
                    custom_filename=custom_filename,
                    prefer_single_file=prefer_single_file,
                    **kwargs,
                )
            except Exception as exc:
                logger.exception(
                    "Unexpected downloader error for platform %s",
                    provider.platform_name,
                )
                return DownloadResult(
                    success=False,
                    platform=provider.platform_name,
                    video_id="",
                    error=f"Downloader gặp lỗi nội bộ: {exc}",
                )
        finally:
            self._download_slots.release()

    def get_channel_videos(self, username_or_url: str, limit: int = 10) -> List[str]:
        """Cào danh sách video từ trang cá nhân của kênh (nếu hỗ trợ)"""
        clean_input = str(username_or_url or "").strip()
        provider = self.get_provider_for_url(clean_input)
        if provider:
            return provider.get_channel_videos(clean_input, limit=limit)
        return []

    def download_batch(
        self,
        urls: List[str],
        dest_dir: Optional[str] = None,
        max_workers: int = 3,
    ) -> Dict[str, Any]:
        """Tải hàng loạt video đa luồng song song"""
        target_dir = dest_dir or self.default_dest_dir
        os.makedirs(target_dir, exist_ok=True)

        clean_urls = list(dict.fromkeys([u.strip() for u in urls if u and str(u).strip()]))
        if not clean_urls:
            return {
                "success": False,
                "message": "Danh sách URL rỗng",
                "downloaded": [],
                "failed": [],
            }

        workers = max(1, min(max_workers, self.max_concurrent_downloads, 10))
        downloaded = []
        failed = []

        def _task(item_url):
            return item_url, self.download(item_url, dest_dir=target_dir)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {executor.submit(_task, u): u for u in clean_urls}
            for future in as_completed(future_map):
                item_url, result = future.result()
                if result.success:
                    downloaded.append(result.to_dict())
                else:
                    failed.append({"url": item_url, "error": result.error})

        return {
            "success": len(downloaded) > 0,
            "total_requested": len(clean_urls),
            "total_downloaded": len(downloaded),
            "total_failed": len(failed),
            "downloaded": downloaded,
            "failed": failed,
        }


# Khởi tạo singleton instance mặc định
default_downloader = DownloaderManager(
    default_dest_dir=os.getenv("DOWNLOAD_DIR", "./downloads")
)
