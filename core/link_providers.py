import base64
import html
import json
import logging
import os
import re
from abc import ABC, abstractmethod
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.parse import urlencode, urljoin
from urllib.request import Request, build_opener

import yt_dlp

from core.security import (
    TIKTOK_HOSTS,
    PublicNetworkRedirectHandler,
    url_matches_hosts,
    validate_public_http_url,
)
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)
_provider_executor = ThreadPoolExecutor(
    max_workers=max(2, int(os.getenv("LINK_PROVIDER_WORKERS", "8"))),
    thread_name_prefix="link-provider",
)


class LinkProviderError(RuntimeError):
    """Một provider không thể bóc link tải từ URL đã nhận."""


class BaseLinkProvider(ABC):
    """Adapter cho một bên cung cấp link tải trực tiếp."""

    name = "base"
    platform = "generic"
    parallel_group: str | None = None

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        pass

    @abstractmethod
    def extract(self, url: str) -> dict:
        """Trả metadata theo shape gần với yt-dlp, tuyệt đối không tải file."""


class SssTikLinkProvider(BaseLinkProvider):
    """Luồng TikTok ưu tiên cho VPS: bóc link trực tiếp từ SSSTik."""

    name = "ssstik"
    platform = "tiktok"
    parallel_group = "tiktok-direct"

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_SSSTIK_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, TIKTOK_HOSTS)

    @staticmethod
    def _plain_text(value: str) -> str:
        without_tags = re.sub(r"<[^>]+>", " ", value or "")
        return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()

    def extract(self, url: str) -> dict:
        endpoint = os.getenv("TIKTOK_SSSTIK_API_URL", "https://ssstik.io/abc?url=dl").strip()
        endpoint = validate_public_http_url(endpoint, resolve_dns=True)
        request = Request(
            endpoint,
            data=urlencode({"id": url, "locale": "en", "tt": "0"}).encode("utf-8"),
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": "https://ssstik.io",
                "Referer": "https://ssstik.io/en",
                "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/124.0.0.0 Mobile Safari/537.36",
            },
            method="POST",
        )
        try:
            opener = build_opener(PublicNetworkRedirectHandler())
            with opener.open(
                request,
                timeout=max(3, int(os.getenv("TIKTOK_PROVIDER_TIMEOUT_SECONDS", "10"))),
            ) as response:
                body = response.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            raise LinkProviderError(f"SSSTik không phản hồi hợp lệ: {exc}") from exc

        links = re.findall(
            r'href="([^"]+)"[^>]*class="[^"]*download[^"]*"',
            body,
            flags=re.IGNORECASE,
        )
        unique_links = list(dict.fromkeys(urljoin("https://ssstik.io/", item) for item in links))
        if not unique_links:
            raise LinkProviderError("SSSTik không trả link video")

        title_match = re.search(
            r'<p[^>]*class="[^"]*maintext[^"]*"[^>]*>(.*?)</p>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        caption = self._plain_text(title_match.group(1)) if title_match else ""

        # Thumbnail (Cover image)
        thumbnail = None
        thumb_match = re.search(r'background-image:\s*url\(([^)]+)\)', body, re.IGNORECASE)
        if thumb_match:
            raw_thumb = thumb_match.group(1).strip("'\" \t\r\n")
            if "/p/" in raw_thumb:
                try:
                    b64_part = raw_thumb.split("/p/", 1)[1].split("?", 1)[0]
                    b64_part += "=" * (-len(b64_part) % 4)
                    decoded = base64.b64decode(b64_part).decode("utf-8", errors="ignore")
                    thumbnail = decoded if decoded.startswith("http") else raw_thumb
                except Exception:
                    thumbnail = raw_thumb
            else:
                thumbnail = raw_thumb

        # Author name & Avatar
        display_name = ""
        author_match = re.search(r'<h2[^>]*>(.*?)</h2>', body, flags=re.IGNORECASE | re.DOTALL)
        if author_match:
            display_name = self._plain_text(author_match.group(1))

        avatar_url = None
        avatar_match = re.search(r'<img[^>]*class="[^"]*result_author[^"]*"[^>]*src="([^"]+)"', body, re.IGNORECASE)
        if avatar_match:
            raw_avatar = avatar_match.group(1).strip("'\" \t\r\n")
            if not display_name:
                alt_match = re.search(r'alt="([^"]+)"', avatar_match.group(0), re.IGNORECASE)
                if alt_match:
                    display_name = self._plain_text(alt_match.group(1))
            if "/a/" in raw_avatar:
                try:
                    b64_part = raw_avatar.split("/a/", 1)[1].split("?", 1)[0]
                    b64_part += "=" * (-len(b64_part) % 4)
                    decoded = base64.b64decode(b64_part).decode("utf-8", errors="ignore")
                    avatar_url = decoded if decoded.startswith("http") else raw_avatar
                except Exception:
                    avatar_url = raw_avatar
            else:
                avatar_url = raw_avatar

        # Video ID & Username
        video_match = re.search(r"/video/(\d+)", url)
        video_id = video_match.group(1) if video_match else ""
        if not video_id:
            for lk in unique_links:
                vid_in_link = re.search(r"/ssstik/(\d+)", lk)
                if vid_in_link:
                    video_id = vid_in_link.group(1)
                    break

        user_match = re.search(r"/@([\w.]+)", url, flags=re.UNICODE)
        username = user_match.group(1) if user_match else ""
        if not display_name:
            display_name = username

        formats = [
            {
                "format_id": f"ssstik-{index}",
                "format_note": "No watermark" if index == 1 else f"Video option {index}",
                "url": media_url,
                "ext": "mp4",
                "vcodec": "unknown",
                "acodec": "unknown",
                "http_headers": {
                    "Referer": "https://ssstik.io/",
                    "User-Agent": "Mozilla/5.0",
                },
            }
            for index, media_url in enumerate(unique_links, start=1)
        ]
        return {
            "id": video_id,
            "title": caption,
            "caption": caption,
            "description": caption,
            "thumbnail": thumbnail,
            "extractor_key": "TikTok",
            "uploader": display_name or username,
            "uploader_id": username,
            "channel": display_name or username,
            "channel_url": f"https://www.tiktok.com/@{username}" if username else None,
            "webpage_url": url,
            "formats": formats,
            "_user": {
                "id": video_id,
                "username": username,
                "display_name": display_name or username,
                "avatar_url": avatar_url,
                "profile_url": f"https://www.tiktok.com/@{username}" if username else None,
            },
            "_link_provider": self.name,
        }


def extract_tiktok_username(channel_input: str) -> str:
    text = str(channel_input or "").strip()
    if not text:
        return ""
    if text.startswith("@"):
        return text.lstrip("@").split("/")[0].split("?")[0].strip()
    match = re.search(r"tiktok\.com/@([a-zA-Z0-9_.-]+)", text)
    if match:
        return match.group(1).strip()
    if "/" not in text and not text.startswith("http"):
        return text.strip().lstrip("@")
    return ""


class TikWmLinkProvider(BaseLinkProvider):
    """Luồng TikTok riêng: lấy link no-watermark trực tiếp từ TikWM."""

    name = "tikwm"
    platform = "tiktok"
    parallel_group = "tiktok-direct"

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_TIKWM_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, TIKTOK_HOSTS)

    def can_handle_channel(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_TIKWM_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and bool(extract_tiktok_username(url))

    @staticmethod
    def _media_format(
        value: Any,
        *,
        format_id: str,
        note: str,
        audio_only: bool = False,
    ) -> dict | None:
        raw_url = str(value or "").strip()
        if not raw_url:
            return None
        media_url = urljoin("https://www.tikwm.com/", raw_url)
        return {
            "format_id": format_id,
            "format_note": note,
            "url": media_url,
            "ext": "mp3" if audio_only else "mp4",
            "vcodec": "none" if audio_only else "unknown",
            "acodec": "unknown",
            "http_headers": {
                "Referer": "https://www.tiktok.com/",
                "User-Agent": "Mozilla/5.0",
            },
        }

    def extract(self, url: str) -> dict:
        endpoint = os.getenv("TIKTOK_TIKWM_API_URL", "https://www.tikwm.com/api/").strip()
        endpoint = validate_public_http_url(endpoint, resolve_dns=True)
        request = Request(
            endpoint,
            data=urlencode({"url": url, "hd": "1"}).encode("utf-8"),
            headers={
                "Accept": "application/json",
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            },
            method="POST",
        )
        try:
            opener = build_opener(PublicNetworkRedirectHandler())
            with opener.open(
                request,
                timeout=max(3, int(os.getenv("TIKTOK_PROVIDER_TIMEOUT_SECONDS", "10"))),
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise LinkProviderError(f"TikWM không phản hồi hợp lệ: {exc}") from exc

        if not isinstance(payload, dict) or payload.get("code") != 0:
            message = str(payload.get("msg") or "TikWM không trả được link") if isinstance(payload, dict) else "Phản hồi TikWM không hợp lệ"
            raise LinkProviderError(message)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise LinkProviderError("TikWM không trả metadata video")

        formats = [
            self._media_format(data.get("hdplay"), format_id="tikwm-hd", note="HD no watermark"),
            self._media_format(data.get("play"), format_id="tikwm-nowm", note="No watermark"),
            self._media_format(data.get("wmplay"), format_id="tikwm-wm", note="Watermark"),
            self._media_format(data.get("music"), format_id="tikwm-audio", note="Audio", audio_only=True),
        ]
        clean_formats = [item for item in formats if item is not None]
        if not any(item.get("vcodec") != "none" for item in clean_formats):
            raise LinkProviderError("TikTok post không có luồng video trực tiếp")

        author = data.get("author") if isinstance(data.get("author"), dict) else {}
        username = str(author.get("unique_id") or "").strip().lstrip("@")
        return {
            "id": str(data.get("id") or ""),
            "title": str(data.get("title") or ""),
            "caption": str(data.get("title") or ""),
            "description": str(data.get("title") or ""),
            "thumbnail": data.get("cover") or data.get("origin_cover"),
            "duration": data.get("duration"),
            "extractor_key": "TikTok",
            "uploader": str(author.get("nickname") or username),
            "uploader_id": username,
            "channel": username,
            "channel_id": str(author.get("id") or ""),
            "channel_url": f"https://www.tiktok.com/@{username}" if username else None,
            "view_count": data.get("play_count"),
            "like_count": data.get("digg_count"),
            "comment_count": data.get("comment_count"),
            "repost_count": data.get("share_count"),
            "download_count": data.get("download_count"),
            "favorite_count": data.get("collect_count"),
            "timestamp": data.get("create_time"),
            "hashtags": data.get("hashtags") or [],
            "webpage_url": url,
            "formats": clean_formats,
            "_user": {
                "id": str(author.get("id") or ""),
                "username": username,
                "display_name": str(author.get("nickname") or username),
                "avatar_url": author.get("avatar"),
                "profile_url": f"https://www.tiktok.com/@{username}" if username else None,
                "bio": str(author.get("signature") or ""),
                "verified": author.get("verified") if isinstance(author.get("verified"), bool) else None,
                "followers": author.get("follower_count"),
                "following": author.get("following_count"),
                "total_likes": author.get("heart_count"),
            },
            "_link_provider": self.name,
        }

    def extract_channel(self, url: str, limit: int = 30) -> dict:
        """Quét danh sách video mới nhất của profile TikTok qua TikWM user posts API."""
        username = extract_tiktok_username(url)
        if not username:
            raise LinkProviderError("Không tìm thấy username TikTok hợp lệ trong URL")

        endpoint = os.getenv("TIKTOK_TIKWM_USER_POSTS_API_URL", "https://www.tikwm.com/api/user/posts").strip()
        endpoint = validate_public_http_url(endpoint, resolve_dns=True)

        items: list[dict] = []
        cursor = 0
        target_limit = max(1, limit)
        timeout = max(3, int(os.getenv("TIKTOK_PROVIDER_TIMEOUT_SECONDS", "10")))

        while len(items) < target_limit:
            page_count = min(target_limit - len(items), 50)
            request = Request(
                endpoint,
                data=urlencode({
                    "unique_id": username,
                    "count": str(page_count),
                    "cursor": str(cursor),
                }).encode("utf-8"),
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                },
                method="POST",
            )
            try:
                opener = build_opener(PublicNetworkRedirectHandler())
                with opener.open(request, timeout=timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            except Exception as exc:
                if items:
                    break
                raise LinkProviderError(f"TikWM User Posts API không phản hồi hợp lệ: {exc}") from exc

            if not isinstance(payload, dict) or payload.get("code") != 0:
                if items:
                    break
                msg = str(payload.get("msg") or "TikWM không lấy được danh sách video của user") if isinstance(payload, dict) else "Phản hồi TikWM không hợp lệ"
                raise LinkProviderError(msg)

            data = payload.get("data")
            if not isinstance(data, dict):
                if items:
                    break
                raise LinkProviderError("TikWM không trả dữ liệu user")

            videos = data.get("videos")
            if not isinstance(videos, list) or not videos:
                break

            for video in videos:
                if not isinstance(video, dict):
                    continue
                video_id = str(video.get("video_id") or video.get("id") or "").strip()
                item_url = f"https://www.tiktok.com/@{username}/video/{video_id}" if video_id else str(video.get("play") or "")
                if not item_url:
                    continue
                thumbnail = video.get("origin_cover") or video.get("cover")
                items.append({
                    "url": item_url,
                    "title": str(video.get("title") or ""),
                    "thumbnail": thumbnail,
                })
                if len(items) >= target_limit:
                    break

            cursor = data.get("cursor")
            has_more = data.get("hasMore")
            if not has_more or not cursor:
                break

        if not items:
            raise LinkProviderError("Kênh TikTok chưa có video hoặc tài khoản đang ở chế độ riêng tư")

        return {
            "extractor_key": "tikwm",
            "entries": items,
        }


class YtDlpLinkProvider(BaseLinkProvider):
    """Fallback tổng quát cho mọi nền tảng yt-dlp hỗ trợ."""

    name = "yt-dlp"
    platform = "generic"

    def can_handle(self, url: str) -> bool:
        return True

    def extract(self, url: str) -> dict:
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
            "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
            "noplaylist": True,
        }
        apply_ytdlp_access_options(options, url)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise LinkProviderError(f"yt-dlp không bóc được link: {exc}") from exc
        if not isinstance(info, dict):
            raise LinkProviderError("yt-dlp không trả metadata hợp lệ")
        info["_link_provider"] = self.name
        return info


class LinkProviderRegistry:
    """Registry có thứ tự ưu tiên, cho phép thêm nhiều bên tích hợp tải."""

    def __init__(self, providers: Iterable[BaseLinkProvider] | None = None) -> None:
        self.providers = list(
            providers or [TikWmLinkProvider(), SssTikLinkProvider(), YtDlpLinkProvider()]
        )

    def register(self, provider: BaseLinkProvider, priority: int = 0) -> None:
        self.providers.insert(max(0, priority), provider)

    def candidates(self, url: str) -> list[BaseLinkProvider]:
        return [provider for provider in self.providers if provider.can_handle(url)]

    def extract(self, url: str) -> dict:
        failures: list[str] = []
        candidates = self.candidates(url)
        handled_groups: set[str] = set()

        for provider in candidates:
            group_name = provider.parallel_group
            if group_name:
                if group_name in handled_groups:
                    continue
                handled_groups.add(group_name)
                group = [item for item in candidates if item.parallel_group == group_name]
                futures = {
                    _provider_executor.submit(item.extract, url): item
                    for item in group
                }
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        info = future.result()
                        if not isinstance(info, dict):
                            raise LinkProviderError("Provider trả dữ liệu không hợp lệ")
                        info.setdefault("_link_provider", item.name)
                        for pending in futures:
                            if pending is not future:
                                pending.cancel()
                        return info
                    except Exception as exc:
                        logger.warning("Link provider %s failed: %s", item.name, exc)
                        failures.append(item.name)
                continue

            try:
                info = provider.extract(url)
                if not isinstance(info, dict):
                    raise LinkProviderError("Provider trả dữ liệu không hợp lệ")
                info.setdefault("_link_provider", provider.name)
                return info
            except Exception as exc:
                logger.warning("Link provider %s failed: %s", provider.name, exc)
                failures.append(provider.name)
        detail = ", ".join(dict.fromkeys(failures)) or "không có provider phù hợp"
        raise LinkProviderError(f"Không thể bóc link tải; provider thất bại: {detail}")

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        for provider in self.providers:
            if hasattr(provider, "can_handle_channel") and provider.can_handle_channel(url):
                try:
                    result = provider.extract_channel(url, limit=limit)
                    if isinstance(result, dict) and result.get("entries"):
                        return result
                except Exception as exc:
                    logger.warning("Provider %s failed channel extraction for %s: %s", provider.name, url, exc)
        return None

    def snapshot(self) -> list[dict]:
        return [
            {"name": provider.name, "platform": provider.platform}
            for provider in self.providers
        ]


default_link_providers = LinkProviderRegistry()
