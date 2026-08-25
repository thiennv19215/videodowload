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
    DOUYIN_HOSTS,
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


class DouyinLinkProvider(BaseLinkProvider):
    """Provider Douyin chuyên biệt: bóc tách video Douyin no-watermark chất lượng cao."""

    name = "douyin"
    platform = "douyin"
    parallel_group = "douyin-direct"

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_DOUYIN_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, DOUYIN_HOSTS)

    def extract(self, url: str) -> dict:
        clean_url = validate_public_http_url(url, resolve_dns=True)
        # 1. Lấy Video ID từ URL trực tiếp hoặc qua redirect link ngắn
        item_id = ""
        match = re.search(r"/video/(\d+)", clean_url) or re.search(r"itemId=(\d+)", clean_url)
        if match:
            item_id = match.group(1)
        else:
            # Resolve link rút gọn như v.douyin.com
            req = Request(
                clean_url,
                headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X)"},
            )
            try:
                opener = build_opener(PublicNetworkRedirectHandler())
                with opener.open(req, timeout=10) as resp:
                    resolved = resp.geturl()
                    match = re.search(r"/video/(\d+)", resolved) or re.search(r"itemId=(\d+)", resolved) or re.search(r"(\d{15,25})", resolved)
                    if match:
                        item_id = match.group(1)
            except Exception as exc:
                raise LinkProviderError(f"Không phân giải được link Douyin: {exc}") from exc

        if not item_id:
            raise LinkProviderError("Không tìm thấy ID video Douyin hợp lệ")

        api_url = f"https://api.amemv.com/aweme/v1/feed/?aweme_id={item_id}"
        api_url = validate_public_http_url(api_url, resolve_dns=True)
        request = Request(
            api_url,
            headers={
                "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X)",
                "Referer": "https://www.douyin.com/",
            },
        )
        try:
            opener = build_opener(PublicNetworkRedirectHandler())
            with opener.open(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise LinkProviderError(f"Douyin API không phản hồi: {exc}") from exc

        aweme_list = payload.get("aweme_list") if isinstance(payload, dict) else []
        item = None
        if isinstance(aweme_list, list):
            for entry in aweme_list:
                if str(entry.get("aweme_id")) == str(item_id):
                    item = entry
                    break
            if not item and aweme_list:
                item = aweme_list[0]

        if not item:
            raise LinkProviderError("Không tìm thấy video Douyin hoặc video đã bị xóa/đặt riêng tư")

        title = str(item.get("desc") or "")
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        author_name = str(author.get("nickname") or "Douyin Creator")
        unique_id = str(author.get("unique_id") or author.get("short_id") or "")
        avatar_urls = author.get("avatar_larger", {}).get("url_list", []) if isinstance(author.get("avatar_larger"), dict) else []
        avatar = avatar_urls[0] if avatar_urls else None

        video = item.get("video") if isinstance(item.get("video"), dict) else {}
        cover_urls = video.get("cover", {}).get("url_list", []) if isinstance(video.get("cover"), dict) else []
        thumbnail = cover_urls[0] if cover_urls else None
        duration = video.get("duration", 0)
        if duration and isinstance(duration, (int, float)) and duration > 1000:
            duration = round(duration / 1000, 2)

        play_urls = video.get("play_addr", {}).get("url_list", []) if isinstance(video.get("play_addr"), dict) else []
        clean_formats = []
        for i, play_url in enumerate(play_urls):
            if not play_url:
                continue
            clean_formats.append({
                "format_id": f"douyin-hd-{i+1}" if i > 0 else "douyin-hd",
                "format_note": "No watermark HD",
                "url": play_url,
                "ext": "mp4",
                "vcodec": "h264",
                "acodec": "aac",
                "http_headers": {
                    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X)",
                    "Referer": "https://www.douyin.com/",
                },
            })

        if not clean_formats:
            raise LinkProviderError("Không trích xuất được luồng tải video Douyin")

        return {
            "id": str(item_id),
            "title": title,
            "caption": title,
            "description": title,
            "thumbnail": thumbnail,
            "duration": duration,
            "extractor_key": "Douyin",
            "uploader": author_name,
            "uploader_id": unique_id,
            "channel": author_name,
            "channel_url": f"https://www.douyin.com/user/{author.get('sec_uid')}" if author.get("sec_uid") else None,
            "webpage_url": url,
            "formats": clean_formats,
            "_user": {
                "id": str(author.get("uid") or ""),
                "username": unique_id,
                "display_name": author_name,
                "avatar_url": avatar,
            },
            "_link_provider": self.name,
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
            providers or [SssTikLinkProvider(), DouyinLinkProvider(), YtDlpLinkProvider()]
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
