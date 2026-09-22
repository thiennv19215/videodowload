import base64
import binascii
import html
import json
import logging
import os
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import Request, build_opener

from core.providers.base import BaseProvider, ProviderError
from core.security import (
    TIKTOK_HOSTS,
    PinnedHTTPHandler,
    PinnedHTTPSHandler,
    PublicNetworkRedirectHandler,
    url_matches_hosts,
    validate_public_http_url,
)
from core.user_agents import get_random_mobile_headers
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


class TikTokProvider(BaseProvider):
    """Bộ bóc tách chuyên biệt cho TikTok: video không logo, avatar, thumbnail HD."""

    name = "tiktok"
    platform = "tiktok"
    parallel_group = "tiktok-direct"
    _ssstik_unavailable_until = 0.0
    _ssstik_lock = threading.Lock()

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_TIKTOK_PROVIDER", os.getenv("ENABLE_SSSTIK_PROVIDER", "true")).lower() in {"true", "1", "yes"}
        return enabled and url_matches_hosts(url, TIKTOK_HOSTS)

    @staticmethod
    def _plain_text(value: str) -> str:
        without_tags = re.sub(r"<[^>]+>", " ", value or "")
        return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()

    @classmethod
    def _ssstik_available(cls) -> bool:
        with cls._ssstik_lock:
            return time.time() >= cls._ssstik_unavailable_until

    @classmethod
    def _mark_ssstik_unavailable(cls) -> None:
        cooldown = max(0.0, float(os.getenv("TIKTOK_SSSTIK_COOLDOWN_SECONDS", "300")))
        with cls._ssstik_lock:
            cls._ssstik_unavailable_until = time.time() + cooldown

    @staticmethod
    def _resolve_short_url(url: str) -> str:
        """Resolve TikTok share links to a usable canonical video URL.

        Some TikTok short links redirect to ``/@/video/0`` for non-browser
        clients.  That redirect is not a video URL, but TikTok's oEmbed
        endpoint can still return the real author and video id.  Prefer that
        recovery path before handing the URL to third-party downloaders.
        """
        host = (urlparse(url).hostname or "").lower().rstrip(".")
        if host not in {"vt.tiktok.com", "vm.tiktok.com"}:
            return url

        def is_canonical_video(value: str) -> bool:
            return bool(
                re.search(
                    r"https?://(?:www\.)?tiktok\.com/@[a-zA-Z0-9_.-]+/video/\d{15,25}(?:[/?#]|$)",
                    value,
                )
            )

        request = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/124.0.0.0 Mobile Safari/537.36",
            },
        )
        try:
            opener = build_opener(
                PinnedHTTPHandler(),
                PinnedHTTPSHandler(),
                PublicNetworkRedirectHandler(),
            )
            with opener.open(request, timeout=5) as response:
                resolved = validate_public_http_url(response.geturl(), resolve_dns=False)
            if url_matches_hosts(resolved, TIKTOK_HOSTS) and is_canonical_video(resolved):
                return resolved

            # TikTok may return a broken fallback such as /@/video/0 while
            # oEmbed still knows the actual video behind the short link.
            oembed_url = "https://www.tiktok.com/oembed?" + urlencode({"url": url})
            oembed_request = Request(
                oembed_url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/124.0.0.0 Mobile Safari/537.36",
                },
            )
            with opener.open(oembed_request, timeout=5) as response:
                payload = json.loads(response.read().decode("utf-8", errors="ignore"))

            candidates = []
            if isinstance(payload, dict):
                embed_id = str(payload.get("embed_product_id") or "").strip()
                author = str(payload.get("author_unique_id") or "").strip()
                if author and embed_id.isdigit():
                    candidates.append(f"https://www.tiktok.com/@{author}/video/{embed_id}")
                embed_html = str(payload.get("html") or "")
                candidates.extend(re.findall(
                    r'https://www\.tiktok\.com/@[a-zA-Z0-9_.-]+/video/\d{15,25}',
                    html.unescape(embed_html),
                ))
            for candidate in candidates:
                if is_canonical_video(candidate):
                    return candidate
        except Exception as exc:  # noqa: BLE001 - metadata enrichment must not block extraction.
            logger.debug("Không resolve được link TikTok rút gọn: %s", exc)
        return url

    def extract(self, url: str) -> dict:
        canonical_url = self._resolve_short_url(url)
        if not self._ssstik_available():
            raise ProviderError("SSSTik đang tạm ngắt do upstream trả 403; chuyển sang fallback")

        endpoint = os.getenv("TIKTOK_SSSTIK_API_URL", "https://ssstik.io/abc?url=dl").strip()
        endpoint = validate_public_http_url(endpoint, resolve_dns=True)
        request = Request(
            endpoint,
            data=urlencode({"id": canonical_url, "locale": "en", "tt": "0"}).encode("utf-8"),
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": "https://ssstik.io",
                "Referer": "https://ssstik.io/en",
                "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 Chrome/124.0.0.0 Mobile Safari/537.36",
            },
            method="POST",
        )
        raw_delays = os.getenv("TIKTOK_PROVIDER_RETRY_DELAYS_SECONDS", "2,5,10")
        try:
            retry_delays = [
                max(0.0, float(item.strip()))
                for item in raw_delays.split(",")
                if item.strip()
            ][:3]
        except ValueError:
            retry_delays = [2.0, 5.0, 10.0]

        unique_links: list[str] = []
        last_error: Exception | None = None
        for attempt in range(len(retry_delays) + 1):
            try:
                opener = build_opener(
                    PinnedHTTPHandler(),
                    PinnedHTTPSHandler(),
                    PublicNetworkRedirectHandler(),
                )
                with opener.open(
                    request,
                    timeout=max(3, int(os.getenv("TIKTOK_PROVIDER_TIMEOUT_SECONDS", "10"))),
                ) as response:
                    body = response.read().decode("utf-8", errors="ignore")
                links = re.findall(
                    r'href="([^"]+)"[^>]*class="[^"]*download[^"]*"',
                    body,
                    flags=re.IGNORECASE,
                )
                unique_links = list(
                    dict.fromkeys(urljoin("https://ssstik.io/", item) for item in links)
                )
                if unique_links:
                    break
                last_error = ProviderError("TikTok upstream tạm thời chưa trả link tải")
            except HTTPError as exc:
                last_error = exc
                if exc.code == 403:
                    self._mark_ssstik_unavailable()
                    logger.warning("SSSTik trả 403; mở circuit breaker trong thời gian cooldown")
                    break
            except Exception as exc:  # noqa: BLE001 - transient upstream failures are retried.
                last_error = exc

            if attempt < len(retry_delays):
                delay = retry_delays[attempt]
                logger.warning(
                    "TikTok provider chưa trả link; retry %s/%s sau %.1fs",
                    attempt + 1,
                    len(retry_delays),
                    delay,
                )
                time.sleep(delay)

        if not unique_links:
            raise ProviderError(
                f"TikTok upstream tạm thời không trả link tải video: {last_error}"
            ) from last_error

        formats = []
        for index, link in enumerate(unique_links, start=1):
            is_audio = "audio" in link.lower() or "mp3" in link.lower()
            formats.append(
                {
                    "format_id": f"tiktok-audio-{index}" if is_audio else f"tiktok-{index}",
                    "format_note": "Audio" if is_audio else "No watermark",
                    "url": link,
                    "ext": "mp3" if is_audio else "mp4",
                    "vcodec": "none" if is_audio else "unknown",
                    "acodec": "unknown",
                    "http_headers": {
                        "Origin": "https://ssstik.io",
                        "Referer": "https://ssstik.io/",
                        "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36",
                    },
                }
            )

        caption_match = re.search(
            r'<p[^>]*class="[^"]*maintext[^"]*"[^>]*>(.*?)</p>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        caption = self._plain_text(caption_match.group(1)) if caption_match else ""

        avatar_url = None
        avatar_match = re.search(
            r'<img[^>]*class="[^"]*result_author[^"]*"[^>]*src="([^"]+)"',
            body,
            flags=re.IGNORECASE,
        )
        if avatar_match:
            raw_avatar_src = avatar_match.group(1).strip()
            avatar_url = raw_avatar_src
            if "/a/" in raw_avatar_src:
                try:
                    encoded_part = raw_avatar_src.split("/a/")[-1].split("?")[0]
                    padding = 4 - (len(encoded_part) % 4)
                    if padding != 4:
                        encoded_part += "=" * padding
                    decoded = base64.b64decode(encoded_part).decode("utf-8", errors="ignore")
                    if decoded.startswith(("http://", "https://")):
                        avatar_url = decoded
                except (binascii.Error, UnicodeDecodeError):
                    logger.debug("Không giải mã được avatar TikTok từ SSSTik")

        author_match = re.search(
            r'<div[^>]*class="pure-u-18-24"[^>]*>.*?<h2[^>]*>(.*?)</h2>',
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not author_match:
            author_match = re.search(
                r'<h2[^>]*>(.*?)</h2>',
                body,
                flags=re.IGNORECASE | re.DOTALL,
            )
        display_name = self._plain_text(author_match.group(1)) if author_match else ""

        thumbnail_url = None
        style_match = re.search(
            r'style="[^"]*background-image:\s*url\(([^)]+)\)',
            body,
            flags=re.IGNORECASE,
        )
        if style_match:
            raw_style_src = style_match.group(1).strip().strip("'\"")
            thumbnail_url = raw_style_src
            if "/p/" in raw_style_src:
                try:
                    encoded_part = raw_style_src.split("/p/")[-1].split("?")[0]
                    padding = 4 - (len(encoded_part) % 4)
                    if padding != 4:
                        encoded_part += "=" * padding
                    decoded = base64.b64decode(encoded_part).decode("utf-8", errors="ignore")
                    if decoded.startswith(("http://", "https://")):
                        thumbnail_url = decoded
                except (binascii.Error, UnicodeDecodeError):
                    logger.debug("Không giải mã được thumbnail TikTok từ SSSTik")

        user_match = re.search(r"tiktok\.com/@([a-zA-Z0-9_.-]+)", canonical_url)
        username = user_match.group(1) if user_match else ""

        video_id = ""
        id_match = re.search(r"/video/(\d+)", canonical_url) or re.search(r"/video/(\d+)", url)
        if id_match:
            video_id = id_match.group(1)
        else:
            for link in unique_links:
                link_id_match = re.search(r"/(\d{15,25})", link)
                if link_id_match:
                    video_id = link_id_match.group(1)
                    break

        return {
            "id": video_id,
            "title": caption or f"TikTok Video {video_id}",
            "caption": caption,
            "description": caption,
            "thumbnail": thumbnail_url,
            "duration": None,
            "extractor_key": "TikTok",
            "uploader": display_name or username,
            "uploader_id": username,
            "channel": display_name or username,
            "channel_id": username,
            "channel_url": f"https://www.tiktok.com/@{username}" if username else None,
            "webpage_url": canonical_url,
            "formats": formats,
            "_user": {
                "id": username,
                "username": username,
                "display_name": display_name or username,
                "avatar_url": avatar_url,
                "profile_url": f"https://www.tiktok.com/@{username}" if username else None,
            },
            "_link_provider": self.name,
        }

    def can_handle_channel(self, url: str) -> bool:
        return self.can_handle(url)

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        import yt_dlp  # type: ignore[import-untyped]
        options = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist",
            "playlistend": max(1, limit),
            "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
            "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
        }
        options["http_headers"] = get_random_mobile_headers()
        apply_ytdlp_access_options(options, url)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=False)
                if isinstance(info, dict):
                    info["_link_provider"] = self.name
                    return info
        except Exception as exc:  # noqa: BLE001 - channel extraction falls back to generic.
            logger.warning("TikTok channel extraction error: %s", exc)
            return None
        return None


# Alias tương thích cũ
SssTikLinkProvider = TikTokProvider
