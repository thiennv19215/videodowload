import logging
import os
from typing import Any

import yt_dlp  # type: ignore[import-untyped]

from core.providers.base import BaseProvider, ProviderError
from core.security import FACEBOOK_HOSTS, url_matches_hosts
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


class FacebookProvider(BaseProvider):
    """Bộ bóc tách chuyên biệt cho Facebook: Reels, Watch, Video post."""

    name = "facebook"
    platform = "facebook"
    parallel_group = "facebook-direct"

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_FACEBOOK_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, FACEBOOK_HOSTS)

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
            raise ProviderError(f"Facebook không bóc được link: {exc}") from exc
        if not isinstance(info, dict):
            raise ProviderError("Facebook không trả metadata hợp lệ")
        info["_link_provider"] = self.name
        return info

    def can_handle_channel(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_FACEBOOK_PROVIDER", "true").lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, FACEBOOK_HOSTS)

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "playlistend": max(1, limit),
            "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
            "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
        }
        apply_ytdlp_access_options(options, url)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise ProviderError(f"Facebook không quét được kênh/page: {exc}") from exc
        if not isinstance(info, dict):
            raise ProviderError("Facebook không trả metadata page hợp lệ")
        info["_link_provider"] = self.name
        return info


# Alias tương thích cũ
FacebookLinkProvider = FacebookProvider
