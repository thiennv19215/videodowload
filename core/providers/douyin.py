import json
import logging
import os
import re
from urllib.request import Request, build_opener

from core.providers.base import BaseProvider, ProviderError
from core.security import (
    DOUYIN_HOSTS,
    PinnedHTTPHandler,
    PinnedHTTPSHandler,
    PublicNetworkRedirectHandler,
    url_matches_hosts,
    validate_public_http_url,
)

logger = logging.getLogger(__name__)


class DouyinProvider(BaseProvider):
    """Bộ bóc tách chuyên biệt cho Douyin: video HD không watermark, ảnh bìa, tác giả."""

    name = "douyin"
    platform = "douyin"
    parallel_group = "douyin-direct"

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_DOUYIN_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, DOUYIN_HOSTS)

    def extract(self, url: str) -> dict:
        clean_url = validate_public_http_url(url, resolve_dns=True)
        item_id = ""
        match = re.search(r"/video/(\d+)", clean_url) or re.search(r"itemId=(\d+)", clean_url)
        if match:
            item_id = match.group(1)
        else:
            req = Request(
                clean_url,
                headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X)"},
            )
            try:
                opener = build_opener(
                    PinnedHTTPHandler(),
                    PinnedHTTPSHandler(),
                    PublicNetworkRedirectHandler(),
                )
                with opener.open(req, timeout=10) as resp:
                    resolved = resp.geturl()
                    match = (
                        re.search(r"/video/(\d+)", resolved)
                        or re.search(r"itemId=(\d+)", resolved)
                        or re.search(r"(\d{15,25})", resolved)
                    )
                    if match:
                        item_id = match.group(1)
            except Exception as exc:
                raise ProviderError(f"Không phân giải được link Douyin: {exc}") from exc

        if not item_id:
            raise ProviderError("Không tìm thấy ID video Douyin hợp lệ")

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
            opener = build_opener(
                PinnedHTTPHandler(),
                PinnedHTTPSHandler(),
                PublicNetworkRedirectHandler(),
            )
            with opener.open(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise ProviderError(f"Douyin API không phản hồi: {exc}") from exc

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
            raise ProviderError("Không tìm thấy video Douyin hoặc video đã bị xóa/đặt riêng tư")

        title = str(item.get("desc") or "")
        author = item.get("author") if isinstance(item.get("author"), dict) else {}
        author_name = str(author.get("nickname") or "Douyin Creator")
        unique_id = str(author.get("unique_id") or author.get("short_id") or "")
        avatar_urls = (
            author.get("avatar_larger", {}).get("url_list", [])
            if isinstance(author.get("avatar_larger"), dict)
            else []
        )
        avatar = avatar_urls[0] if avatar_urls else None

        video = item.get("video") if isinstance(item.get("video"), dict) else {}
        cover_urls = (
            video.get("cover", {}).get("url_list", [])
            if isinstance(video.get("cover"), dict)
            else []
        )
        thumbnail = cover_urls[0] if cover_urls else None
        duration = video.get("duration", 0)
        if duration and isinstance(duration, (int, float)) and duration > 1000:
            duration = round(duration / 1000, 2)

        play_urls = (
            video.get("play_addr", {}).get("url_list", [])
            if isinstance(video.get("play_addr"), dict)
            else []
        )
        clean_formats = []
        for i, play_url in enumerate(play_urls):
            if not play_url:
                continue
            clean_formats.append(
                {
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
                }
            )

        if not clean_formats:
            raise ProviderError("Không trích xuất được luồng tải video Douyin")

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
            "channel_url": f"https://www.douyin.com/user/{author.get('sec_uid')}"
            if author.get("sec_uid")
            else None,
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

    def can_handle_channel(self, url: str) -> bool:
        return self.can_handle(url)


# Alias tương thích cũ
DouyinLinkProvider = DouyinProvider
