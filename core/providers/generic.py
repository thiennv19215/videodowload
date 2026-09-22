import logging
import os
from typing import Any
from urllib.parse import urlparse

import yt_dlp  # type: ignore[import-untyped]

from core.providers.base import BaseProvider, ProviderError
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


class GenericProvider(BaseProvider):
    """Bộ bóc tách tổng quát cho mọi nền tảng khác qua yt-dlp."""

    name = "generic"
    platform = "generic"

    def can_handle(self, url: str) -> bool:
        return True

    def extract(self, url: str) -> dict:
        is_tiktok = (urlparse(url).hostname or "").lower().endswith("tiktok.com")
        retries = max(0, int(os.getenv("YTDLP_RETRIES", "3")))
        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
            "retries": min(retries, max(0, int(os.getenv("YTDLP_TIKTOK_RETRIES", "1")))) if is_tiktok else retries,
            "noplaylist": True,
        }
        if is_tiktok:
            app_info = os.getenv("TIKTOK_APP_INFO", "").strip()
            if app_info:
                options["extractor_args"] = {"tiktok": {"app_info": app_info}}
        apply_ytdlp_access_options(options, url)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise ProviderError(f"Generic provider không bóc được link: {exc}") from exc
        if not isinstance(info, dict):
            raise ProviderError("Generic provider không trả metadata hợp lệ")
        info["_link_provider"] = self.name
        return info

    def can_handle_channel(self, url: str) -> bool:
        return True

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
            raise ProviderError(f"Generic provider không quét được playlist: {exc}") from exc
        if not isinstance(info, dict):
            raise ProviderError("Generic provider không trả metadata playlist hợp lệ")
        info["_link_provider"] = self.name
        return info


# Alias tương thích cũ
YtDlpLinkProvider = GenericProvider
