"""RedNote/Xiaohongshu extraction provider.

RedNote share links may require a logged-in web_session cookie. Configure an
Netscape-format cookie file with the existing YTDLP_COOKIES_FILE setting.
"""

from __future__ import annotations

import http.cookiejar
import logging
import os
from typing import Any
from urllib.parse import urlparse, urlunparse
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

import yt_dlp  # type: ignore[import-untyped]

from core.providers.base import BaseProvider, ProviderError
from core.security import (
    PinnedHTTPHandler,
    PinnedHTTPSHandler,
    REDNOTE_HOSTS,
    validate_public_http_url,
    validate_public_video_url,
)
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class _RedNoteRedirectHandler(HTTPRedirectHandler):
    """Keep share-link redirects on public RedNote/Xiaohongshu hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_video_url(newurl, allowed_hosts=REDNOTE_HOSTS)
        validate_public_http_url(newurl, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class RedNoteProvider(BaseProvider):
    """Extract RedNote and Xiaohongshu videos using yt-dlp."""

    name = "rednote"
    platform = "rednote"

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
        return any(host == allowed or host.endswith("." + allowed) for allowed in REDNOTE_HOSTS)

    @staticmethod
    def _cookie_jar() -> http.cookiejar.MozillaCookieJar | None:
        cookie_file = os.getenv("YTDLP_COOKIES_FILE", "").strip()
        if not cookie_file or not os.path.isfile(cookie_file):
            return None
        jar = http.cookiejar.MozillaCookieJar(cookie_file)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except Exception as exc:
            raise ProviderError(
                "Không đọc được cookie Netscape trong YTDLP_COOKIES_FILE"
            ) from exc
        return jar

    def _resolve_share_url(self, url: str) -> str:
        validate_public_video_url(url, allowed_hosts=REDNOTE_HOSTS)
        validate_public_http_url(url, resolve_dns=True)

        handlers: list[Any] = [
            PinnedHTTPHandler(),
            PinnedHTTPSHandler(),
            _RedNoteRedirectHandler(),
        ]
        cookie_jar = self._cookie_jar()
        if cookie_jar is not None:
            handlers.append(HTTPCookieProcessor(cookie_jar))

        timeout = max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "20")))
        request = Request(
            url,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        try:
            with build_opener(*handlers).open(request, timeout=timeout) as response:
                resolved_url = response.geturl()
        except Exception as exc:
            raise ProviderError(f"Không mở được link chia sẻ RedNote ({type(exc).__name__})") from exc

        path = urlparse(resolved_url).path.lower().rstrip("/")
        if path.endswith("/login") or path == "login":
            raise ProviderError(
                "RedNote login required; configure a valid web_session cookie "
                "in YTDLP_COOKIES_FILE"
            )
        return resolved_url

    @staticmethod
    def _normalize_extractor_url(url: str) -> str:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
        if host == "rednote.com" or host.endswith(".rednote.com"):
            netloc = "www.xiaohongshu.com"
            if parsed.port:
                netloc = f"{netloc}:{parsed.port}"
            return urlunparse(parsed._replace(netloc=netloc))
        return url

    def extract(self, url: str) -> dict:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
        is_share_link = host == "xhslink.com" or host.endswith(".xhslink.com")
        resolved_url = self._resolve_share_url(url) if is_share_link else url
        extractor_url = self._normalize_extractor_url(resolved_url)

        options: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": max(
                5,
                int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "20")),
            ),
            "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
        }
        apply_ytdlp_access_options(options, url)

        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(extractor_url, download=False)
        except Exception as exc:
            logger.warning("RedNote extraction failed (%s)", type(exc).__name__)
            raise ProviderError(f"RedNote không bóc được video ({type(exc).__name__})") from exc
        if not isinstance(info, dict):
            raise ProviderError("RedNote không trả metadata video hợp lệ")

        info.setdefault("webpage_url", url)
        info["_link_provider"] = self.name
        return info
