import os
import re
import time
from typing import Optional
from urllib.parse import parse_qs, urlparse

from core.base import BaseDownloader
from core.file_safety import build_output_path
from core.models import DownloadResult
from core.security import (
    YOUTUBE_HOSTS,
    url_matches_hosts,
    validate_public_video_url,
)
from core.ytdlp_runner import check_video_stream, format_attempts, run_ytdlp_download


def find_youtube_cookies_file() -> Optional[str]:
    configured = os.getenv("YOUTUBE_COOKIES_FILE", "").strip()
    possible = [
        configured,
        "youtube_cookies.txt",
        os.path.join("cookies", "youtube_cookies.txt"),
    ]
    for path in possible:
        if path and os.path.isfile(path) and os.path.getsize(path) > 10:
            return os.path.abspath(path)
    return None


def extract_youtube_video_id(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    if host == "youtu.be" or host.endswith(".youtu.be"):
        return parsed.path.strip("/").split("/", 1)[0]

    query_id = parse_qs(parsed.query).get("v", [""])[0]
    if query_id:
        return query_id

    match = re.search(r"/(?:shorts|live|embed)/([a-zA-Z0-9_-]{6,})", parsed.path)
    return match.group(1) if match else ""


class YouTubeDownloader(BaseDownloader):
    platform_name = "youtube"

    def can_handle(self, url: str) -> bool:
        return url_matches_hosts(str(url or "").strip(), YOUTUBE_HOSTS)

    def download(
        self,
        url: str,
        dest_dir: str = "./downloads",
        custom_filename: Optional[str] = None,
        *,
        prefer_single_file: bool = False,
        **kwargs,
    ) -> DownloadResult:
        clean_url = validate_public_video_url(
            url,
            resolve_dns=True,
            allowed_hosts=YOUTUBE_HOSTS,
        )
        video_id = extract_youtube_video_id(clean_url) or str(int(time.time() * 1000))
        save_path = build_output_path(
            dest_dir,
            default_stem=f"youtube_{video_id}",
            custom_filename=custom_filename,
        )
        cookies_file = find_youtube_cookies_file()

        for format_selector, merge_format in format_attempts(prefer_single_file):
            if os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except OSError:
                    pass

            result = run_ytdlp_download(
                clean_url,
                save_path,
                format_selector=format_selector,
                referer="https://www.youtube.com/",
                cookies_file=cookies_file,
                merge_output_format=merge_format,
            )
            if result.succeeded and check_video_stream(save_path):
                return DownloadResult(
                    success=True,
                    platform=self.platform_name,
                    video_id=video_id,
                    file_path=os.path.abspath(save_path),
                    engine="yt-dlp-youtube",
                )

        return DownloadResult(
            success=False,
            platform=self.platform_name,
            video_id=video_id,
            error="Không thể tải video YouTube công khai từ URL này.",
        )
