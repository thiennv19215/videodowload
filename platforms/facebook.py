import os
import re
import time
import urllib.parse
import urllib.request
from typing import Optional

from core.base import BaseDownloader
from core.file_safety import build_output_path
from core.http_download import stream_response_to_file
from core.models import DownloadResult
from core.security import (
    FACEBOOK_HOSTS,
    PublicNetworkRedirectHandler,
    VideoHostRedirectHandler,
    validate_public_http_url,
    validate_public_video_url,
    url_matches_hosts,
)
from core.ytdlp_runner import check_video_stream, format_attempts, run_ytdlp_download

DEFAULT_FB_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9,vi;q=0.8',
}


def find_facebook_cookies_file() -> Optional[str]:
    """Tìm file cookies để hỗ trợ tải video FB cần đăng nhập."""
    possible = [
        "facebook_cookies.txt",
        "fb_cookies.txt",
        "cookies.txt",
        os.path.join("cookies", "facebook_cookies.txt"),
    ]
    for p in possible:
        if os.path.exists(p) and os.path.getsize(p) > 10:
            return os.path.abspath(p)
    return None


class FacebookDownloader(BaseDownloader):
    platform_name: str = "facebook"

    def can_handle(self, url: str) -> bool:
        return url_matches_hosts(str(url or "").strip(), FACEBOOK_HOSTS)

    def resolve_canonical_url(self, url: str) -> str:
        clean_url = str(url or "").strip()
        if "fb.watch" in clean_url or "fb.me" in clean_url or "fb.com" in clean_url:
            try:
                validate_public_video_url(clean_url, allowed_hosts=FACEBOOK_HOSTS)
                req = urllib.request.Request(clean_url, headers=DEFAULT_FB_HEADERS)
                opener = urllib.request.build_opener(VideoHostRedirectHandler(FACEBOOK_HOSTS))
                with opener.open(req, timeout=8) as resp:
                    return resp.geturl()
            except Exception:
                pass
        return clean_url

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
        url = validate_public_video_url(
            url,
            resolve_dns=True,
            allowed_hosts=FACEBOOK_HOSTS,
        )
        target_url = self.resolve_canonical_url(url)
        timestamp = int(time.time() * 1000)
        res_id = str(timestamp)
        save_path = build_output_path(
            dest_dir,
            default_stem=f"facebook_{res_id}",
            custom_filename=custom_filename,
        )

        # 1. Trích xuất trực tiếp stream HD/SD từ HTML công khai
        try:
            req = urllib.request.Request(target_url, headers=DEFAULT_FB_HEADERS)
            opener = urllib.request.build_opener(VideoHostRedirectHandler(FACEBOOK_HOSTS))
            with opener.open(req, timeout=10) as resp:
                html = resp.read().decode('utf-8', errors='ignore')

                sd_match = re.search(r'browser_native_sd_url":"([^"]+)"', html) or re.search(r'sd_src_no_ratelimit:"([^"]+)"', html)
                hd_match = re.search(r'browser_native_hd_url":"([^"]+)"', html) or re.search(r'hd_src_no_ratelimit:"([^"]+)"', html)

                video_stream_url = ""
                if hd_match and not prefer_single_file:
                    video_stream_url = hd_match.group(1).replace(r'\/', '/')
                elif sd_match:
                    video_stream_url = sd_match.group(1).replace(r'\/', '/')

                if video_stream_url:
                    video_stream_url = validate_public_http_url(video_stream_url, resolve_dns=True)
                    dl_req = urllib.request.Request(video_stream_url, headers=DEFAULT_FB_HEADERS)
                    media_opener = urllib.request.build_opener(PublicNetworkRedirectHandler())
                    with media_opener.open(dl_req, timeout=30) as v_resp:
                        stream_response_to_file(v_resp, save_path)

                    if check_video_stream(save_path):
                        return DownloadResult(
                            success=True,
                            platform="facebook",
                            video_id=res_id,
                            file_path=os.path.abspath(save_path),
                            engine="fb-direct-scraper",
                        )
        except Exception:
            pass

        # 2. Fallback qua yt-dlp với Cookie Facebook
        cookies_file = find_facebook_cookies_file()
        try:
            for format_selector, merge_format in format_attempts(prefer_single_file):
                if os.path.exists(save_path):
                    try:
                        os.remove(save_path)
                    except OSError:
                        pass

                result = run_ytdlp_download(
                    target_url,
                    save_path,
                    format_selector=format_selector,
                    referer="https://www.facebook.com/",
                    cookies_file=cookies_file,
                    merge_output_format=merge_format,
                )
                if result.succeeded and check_video_stream(save_path):
                    return DownloadResult(
                        success=True,
                        platform="facebook",
                        video_id=res_id,
                        file_path=os.path.abspath(save_path),
                        engine="yt-dlp",
                    )
        except Exception as exc:
            return DownloadResult(success=False, platform="facebook", video_id=res_id, error=str(exc))

        return DownloadResult(
            success=False,
            platform="facebook",
            video_id=res_id,
            error="Không thể tải video Facebook (video riêng tư hoặc link đã bị gỡ).",
        )
