import os
from typing import Any

from core.security import detect_video_platform
from yt_dlp.networking.impersonate import ImpersonateTarget


def apply_ytdlp_access_options(options: dict[str, Any], url: str) -> dict[str, Any]:
    """Apply shared proxy/cookie settings to every active yt-dlp code path."""
    if detect_video_platform(url) == "tiktok":
        impersonate = os.getenv("TIKTOK_IMPERSONATE", "chrome").strip()
        if impersonate:
            options["impersonate"] = ImpersonateTarget.from_str(impersonate)

    proxy = os.getenv("YTDLP_PROXY", "").strip()
    if proxy:
        options["proxy"] = proxy

    cookie_candidates: list[str] = []
    if detect_video_platform(url) == "youtube":
        cookie_candidates.append(os.getenv("YOUTUBE_COOKIES_FILE", "").strip())
    cookie_candidates.append(os.getenv("YTDLP_COOKIES_FILE", "").strip())
    cookie_file = next((path for path in cookie_candidates if path and os.path.isfile(path)), "")
    if cookie_file:
        options["cookiefile"] = cookie_file
    return options


def ytdlp_access_snapshot() -> dict[str, bool]:
    youtube_cookie = os.getenv("YOUTUBE_COOKIES_FILE", "").strip()
    common_cookie = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    return {
        "proxy_configured": bool(os.getenv("YTDLP_PROXY", "").strip()),
        "youtube_cookies_available": bool(youtube_cookie and os.path.isfile(youtube_cookie)),
        "common_cookies_available": bool(common_cookie and os.path.isfile(common_cookie)),
    }
