import os
import re
import time
import urllib.parse
import urllib.request
import json
from typing import Optional, Tuple, List

from core.base import BaseDownloader
from core.file_safety import build_output_path
from core.http_download import stream_response_to_file
from core.models import DownloadResult
from core.security import (
    PublicNetworkRedirectHandler,
    VideoHostRedirectHandler,
    validate_public_http_url,
    validate_public_video_url,
    DOUYIN_HOSTS,
    url_matches_hosts,
)
from core.ytdlp_runner import check_video_stream, format_attempts, run_ytdlp_download


class DouyinDownloader(BaseDownloader):
    platform_name: str = "douyin"

    def can_handle(self, url: str) -> bool:
        return url_matches_hosts(str(url or "").strip(), DOUYIN_HOSTS)

    def resolve_canonical_url(self, url: str) -> Tuple[str, str]:
        clean_url = str(url or "").strip()
        validate_public_video_url(
            clean_url,
            resolve_dns=True,
            allowed_hosts=DOUYIN_HOSTS,
        )
        canonical = clean_url
        if "v.douyin.com" in clean_url or "iesdouyin.com" in clean_url:
            try:
                req = urllib.request.Request(clean_url, headers={
                    'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15'
                })
                opener = urllib.request.build_opener(VideoHostRedirectHandler(DOUYIN_HOSTS))
                with opener.open(req, timeout=8) as resp:
                    canonical = resp.geturl()
            except Exception:
                pass

        vid_match = re.search(r'/video/(\d+)', canonical) or re.search(r'(\d{16,22})', canonical)
        video_id = vid_match.group(1) if vid_match else ""
        return canonical, video_id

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
        canonical_url, video_id = self.resolve_canonical_url(url)
        target_url = canonical_url if canonical_url else url
        res_id = str(video_id or int(time.time() * 1000))
        save_path = build_output_path(
            dest_dir,
            default_stem=f"douyin_{res_id}",
            custom_filename=custom_filename,
        )

        # 1. Thử qua TikWM API hỗ trợ Douyin
        try:
            api_url = "https://www.tikwm.com/api/"
            data = urllib.parse.urlencode({"url": target_url}).encode()
            req = urllib.request.Request(api_url, data=data, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Content-Type": "application/x-www-form-urlencoded"
            })
            with urllib.request.urlopen(req, timeout=10) as resp:
                res_data = json.loads(resp.read().decode("utf-8"))
                if res_data.get('code') == 0:
                    data_obj = res_data.get('data', {})
                    play_url = data_obj.get('play') or data_obj.get('wmplay')
                    raw_title = data_obj.get('title', '')
                    author_nick = data_obj.get('author', {}).get('nickname', '')

                    play_url = validate_public_http_url(play_url, resolve_dns=True)
                    dl_req = urllib.request.Request(play_url, headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                        "Referer": "https://www.douyin.com/"
                    })
                    media_opener = urllib.request.build_opener(PublicNetworkRedirectHandler())
                    with media_opener.open(dl_req, timeout=25) as v_resp:
                        stream_response_to_file(v_resp, save_path)

                    if check_video_stream(save_path):
                        return DownloadResult(
                            success=True,
                            platform="douyin",
                            video_id=res_id,
                            file_path=os.path.abspath(save_path),
                            title=raw_title,
                            author=author_nick,
                            engine="tikwm-douyin",
                        )
        except Exception:
            pass

        # 2. Fallback qua yt-dlp với Douyin extractor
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
                    referer="https://www.douyin.com/",
                    merge_output_format=merge_format,
                )
                if result.succeeded and check_video_stream(save_path):
                    return DownloadResult(
                        success=True,
                        platform="douyin",
                        video_id=res_id,
                        file_path=os.path.abspath(save_path),
                        engine="yt-dlp",
                    )
        except Exception as exc:
            return DownloadResult(success=False, platform="douyin", video_id=res_id, error=str(exc))

        return DownloadResult(
            success=False,
            platform="douyin",
            video_id=res_id,
            error="Không thể tải video Douyin (link hết hạn hoặc yêu cầu cookie nội địa Trung Quốc).",
        )
