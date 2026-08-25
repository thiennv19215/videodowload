import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from typing import List, Tuple, Optional

from core.base import BaseDownloader
from core.file_safety import build_output_path
from core.http_download import stream_response_to_file
from core.models import DownloadResult
from core.security import (
    TIKTOK_HOSTS,
    PublicNetworkRedirectHandler,
    VideoHostRedirectHandler,
    validate_public_http_url,
    validate_public_video_url,
    url_matches_hosts,
)
from core.ytdlp_runner import (
    check_video_stream,
    format_attempts,
    run_ytdlp_download,
)


class TikTokDownloader(BaseDownloader):
    platform_name: str = "tiktok"

    def can_handle(self, url: str) -> bool:
        raw = str(url or "").lower().strip()
        return (
            url_matches_hosts(raw, TIKTOK_HOSTS)
            or (raw.isdigit() and len(raw) >= 15)
            or raw.startswith("@")
        )

    def resolve_canonical_url(self, url: str) -> Tuple[str, str]:
        """Chuẩn hóa link rút gọn thành link canonical và bóc tách video ID."""
        clean_url = str(url or "").strip()
        if not clean_url:
            return "", ""

        canonical = clean_url
        if any(prefix in clean_url for prefix in ["vt.tiktok.com", "vm.tiktok.com", "t.tiktok.com"]):
            try:
                validate_public_video_url(clean_url, allowed_hosts=TIKTOK_HOSTS)
                req = urllib.request.Request(clean_url, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })
                opener = urllib.request.build_opener(VideoHostRedirectHandler(TIKTOK_HOSTS))
                with opener.open(req, timeout=5) as resp:
                    canonical = resp.geturl()
            except Exception:
                pass

        vid_match = re.search(r'/video/(\d+)', canonical) or re.search(r'(\d{16,22})', canonical)
        video_id = vid_match.group(1) if vid_match else ""
        return canonical, video_id

    def extract_username(self, channel_input: str) -> str:
        """Trích xuất username kênh từ link profile hoặc input @username."""
        text = str(channel_input or "").strip()
        if not text:
            return ""

        direct_user_match = re.search(r'/@([a-zA-Z0-9_\.]+)', text)
        if direct_user_match:
            return direct_user_match.group(1).strip()

        cleaned = re.sub(r'https?://([a-zA-Z0-9_\-]+\.)?tiktok\.com/@?', '', text, flags=re.IGNORECASE)
        cleaned = cleaned.replace("@", "").split("?")[0].strip()
        parts = [p for p in cleaned.split("/") if p]
        return parts[0].strip() if parts else ""

    def download(
        self,
        url: str,
        dest_dir: str = "./downloads",
        custom_filename: Optional[str] = None,
        *,
        prefer_single_file: bool = False,
        allow_auto_rotate: Optional[bool] = None,
        **kwargs,
    ) -> DownloadResult:
        os.makedirs(dest_dir, exist_ok=True)
        url = validate_public_video_url(
            url,
            resolve_dns=True,
            allowed_hosts=TIKTOK_HOSTS,
        )
        canonical_url, video_id = self.resolve_canonical_url(url)
        target_url = canonical_url if canonical_url else url

        url_author_match = re.search(r'/@([a-zA-Z0-9_\.]+)', target_url)
        fallback_author = url_author_match.group(1) if url_author_match else ""
        failure_signals = []
        auto_rotate_enabled = (
            allow_auto_rotate
            if allow_auto_rotate is not None
            else os.getenv("ENABLE_AUTO_IP_ROTATION", "false").lower()
            in ("true", "1", "yes")
        )

        # ==========================================
        # 1. Tầng 1: SSSTik Engine (Tối ưu TikTok Shop / Affiliate)
        # ==========================================
        for candidate_url in [url.strip(), target_url.split("?")[0], target_url]:
            if not candidate_url:
                continue
            try:
                ssstik_url = "https://ssstik.io/abc?url=dl"
                data = urllib.parse.urlencode({"id": candidate_url, "locale": "en", "tt": "0"}).encode()
                req = urllib.request.Request(ssstik_url, data=data, headers={
                    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
                    "Origin": "https://ssstik.io",
                    "Referer": "https://ssstik.io/en",
                })
                with urllib.request.urlopen(req, timeout=10) as resp:
                    html_content = resp.read().decode('utf-8', errors='ignore')
                    title_match = re.search(r'<p class="maintext">([^<]+)</p>', html_content)
                    raw_title = title_match.group(1).strip() if title_match else ""

                    author_match = re.search(r'<h2>([^<]+)</h2>', html_content)
                    author_display = author_match.group(1).strip() if author_match else fallback_author

                    links = re.findall(r'href="([^"]+)"[^>]*class="[^"]*download[^"]*"', html_content)
                    for dl_url in links:
                        if not dl_url.startswith("http") or "/m/" in dl_url or "music" in dl_url:
                            continue
                        dl_url = validate_public_http_url(dl_url, resolve_dns=True)
                        res_id = str(video_id or int(time.time() * 1000))
                        save_path = build_output_path(
                            dest_dir,
                            default_stem=f"tiktok_{res_id}",
                            custom_filename=custom_filename,
                        )

                        dl_req = urllib.request.Request(dl_url, headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                            "Referer": "https://ssstik.io/",
                        })
                        media_opener = urllib.request.build_opener(PublicNetworkRedirectHandler())
                        with media_opener.open(dl_req, timeout=25) as v_resp:
                            stream_response_to_file(v_resp, save_path)

                        if check_video_stream(save_path):
                            return DownloadResult(
                                success=True,
                                platform="tiktok",
                                video_id=res_id,
                                file_path=os.path.abspath(save_path),
                                title=raw_title,
                                author=author_display,
                                author_username=fallback_author,
                                engine="ssstik",
                            )
                        else:
                            try:
                                os.remove(save_path)
                            except OSError:
                                pass
            except Exception as exc:
                failure_signals.append(exc)

        # ==========================================
        # 2. Tầng 2: TikWM API Fallback
        # ==========================================
        for candidate_url in [url.strip(), target_url.split("?")[0], target_url]:
            if not candidate_url:
                continue
            try:
                api_url = "https://www.tikwm.com/api/"
                data = urllib.parse.urlencode({"url": candidate_url}).encode()
                req = urllib.request.Request(api_url, data=data, headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                    "Content-Type": "application/x-www-form-urlencoded"
                })
                with urllib.request.urlopen(req, timeout=8) as resp:
                    res_data = json.loads(resp.read().decode("utf-8"))
                    if res_data.get('code') == 0:
                        data_obj = res_data.get('data', {})
                        play_url = data_obj.get('play') or data_obj.get('wmplay')
                        raw_title = data_obj.get('title', '')
                        res_id = str(data_obj.get('id') or video_id or int(time.time() * 1000))
                        author_data = data_obj.get('author', {})
                        author_nick = author_data.get('nickname', '')
                        author_uid = str(author_data.get('unique_id') or '').strip().replace("@", "")

                        save_path = build_output_path(
                            dest_dir,
                            default_stem=f"tiktok_{res_id}",
                            custom_filename=custom_filename,
                        )

                        play_url = validate_public_http_url(play_url, resolve_dns=True)
                        dl_req = urllib.request.Request(play_url, headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                            "Referer": "https://www.tiktok.com/"
                        })
                        media_opener = urllib.request.build_opener(PublicNetworkRedirectHandler())
                        with media_opener.open(dl_req, timeout=25) as v_resp:
                            stream_response_to_file(v_resp, save_path)

                        if check_video_stream(save_path):
                            return DownloadResult(
                                success=True,
                                platform="tiktok",
                                video_id=res_id,
                                file_path=os.path.abspath(save_path),
                                title=raw_title,
                                author=author_nick or author_uid,
                                author_username=author_uid or fallback_author,
                                engine="tikwm",
                            )
                        else:
                            try:
                                os.remove(save_path)
                            except OSError:
                                pass
            except Exception as exc:
                failure_signals.append(exc)

        # ==========================================
        # 3. Tầng 3: yt-dlp Engine Fallback
        # ==========================================
        res_id = video_id or str(int(time.time() * 1000))
        save_path = build_output_path(
            dest_dir,
            default_stem=f"tiktok_{res_id}",
            custom_filename=custom_filename,
        )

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
                    referer="https://www.tiktok.com/",
                    merge_output_format=merge_format,
                )
                if result.succeeded and check_video_stream(save_path):
                    return DownloadResult(
                        success=True,
                        platform="tiktok",
                        video_id=res_id,
                        file_path=os.path.abspath(save_path),
                        author=fallback_author,
                        author_username=fallback_author,
                        engine="yt-dlp",
                    )
        except Exception as exc:
            failure_signals.append(exc)

        return DownloadResult(
            success=False,
            platform="tiktok",
            video_id=video_id,
            error="Không thể tải video TikTok (bị chặn hoặc video dạng Slide ảnh/Riêng tư).",
        )

    def get_channel_videos(self, username_or_url: str, limit: int = 10, **kwargs) -> List[str]:
        """Cào danh sách video ID mới nhất từ kênh TikTok (ưu tiên TikWM, fallback yt-dlp)."""
        username = self.extract_username(username_or_url)
        if not username:
            return []

        channel_url = f"https://www.tiktok.com/@{username}"
        try:
            from core.link_providers import TikWmLinkProvider
            tikwm_provider = TikWmLinkProvider()
            if tikwm_provider.can_handle_channel(channel_url):
                res = tikwm_provider.extract_channel(channel_url, limit=limit)
                entries = res.get("entries") or []
                urls = [str(item.get("url") or "").strip() for item in entries if str(item.get("url") or "").strip()]
                if urls:
                    return urls[:limit]
        except Exception:
            pass

        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--flat-playlist",
            "--playlist-end", str(max(1, limit * 2)),
            "--socket-timeout", "10",
            "--user-agent", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
            "--print", "%(id)s",
            channel_url
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, errors='ignore', timeout=30)
            ids = [line.strip() for line in res.stdout.splitlines() if line.strip().isdigit()]
            unique_ids = list(dict.fromkeys(ids))
            return [f"https://www.tiktok.com/@{username}/video/{vid}" for vid in unique_ids[:limit]]
        except Exception:
            return []

