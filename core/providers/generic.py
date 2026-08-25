import logging
import os
from typing import Any

import yt_dlp

from core.providers.base import BaseLinkProvider, LinkProviderError
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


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
