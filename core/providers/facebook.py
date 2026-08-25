import logging
import os
from typing import Any

import yt_dlp

from core.providers.base import BaseLinkProvider, LinkProviderError
from core.security import FACEBOOK_HOSTS, url_matches_hosts
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


class FacebookLinkProvider(BaseLinkProvider):
    """Provider Facebook chuyên biệt cho Reels, Watch, Video post."""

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
            raise LinkProviderError(f"Facebook không bóc được link: {exc}") from exc
        if not isinstance(info, dict):
            raise LinkProviderError("Facebook không trả metadata hợp lệ")
        info["_link_provider"] = self.name
        return info
