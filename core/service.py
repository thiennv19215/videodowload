import copy
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ThreadPoolExecutor,
    wait,
)
from concurrent.futures import (
    TimeoutError as FutureTimeoutError,
)
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlparse

import yt_dlp  # type: ignore[import-untyped]

from core.providers import LinkProviderError, default_link_providers
from core.security import detect_video_platform, validate_public_http_url
from core.stream import token_store
from core.user_agents import get_random_mobile_headers
from core.ytdlp_options import apply_ytdlp_access_options, ytdlp_access_snapshot

logger = logging.getLogger(__name__)
DEFAULT_MAX_CONCURRENT_EXTRACTS = 4
_batch_executor = ThreadPoolExecutor(
    max_workers=max(1, int(os.getenv("MAX_GLOBAL_BATCH_WORKERS", "20"))),
    thread_name_prefix="batch-extract",
)


# ==============================================================================
# 1. ERROR CLASSIFICATION
# ==============================================================================
class ExtractError(RuntimeError):
    def __init__(
        self,
        message: str,
        code: str = "extract_failed",
        status_code: int = 400,
        detail: str = "",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.detail = detail or message


def classify_extract_error(exc: Exception, url: str = "") -> ExtractError:
    """Phân loại lỗi kỹ thuật thành lỗi thực tế dễ hiểu cho client và người dùng."""
    if isinstance(exc, ExtractError):
        return exc

    err_str = str(exc).lower()

    # Phản hồi extractor bất thường thường là lỗi upstream tạm thời, không đủ
    # căn cứ để kết luận video đã bị xóa.
    if any(k in err_str for k in (
        "unexpected response from webpage request",
        "upstream tạm thời",
        "temporarily unavailable",
        "service unavailable",
    )):
        return ExtractError(
            message="Nguồn TikTok tạm thời chưa trả được video. Vui lòng thử lại sau",
            code="upstream_temporarily_unavailable",
            status_code=503,
            detail=str(exc),
        )

    # 1. Kênh không tồn tại / không tìm thấy user ID
    if any(k in err_str for k in ("unable to extract secondary user id", "unable to recognize tab", "user not found", "account not found", "no public videos", "không có video", "channel not found")):
        return ExtractError(
            message="Không tìm thấy kênh/tài khoản này hoặc kênh chưa có video công khai nào",
            code="channel_not_found",
            status_code=404,
            detail=str(exc),
        )

    # 2. Video không tồn tại / Đã bị xóa
    if any(k in err_str for k in ("not found", "404", "does not exist", "video unavailable", "video has been removed", "deleted", "no video found", "không tìm thấy")):
        return ExtractError(
            message="Video không tồn tại hoặc đã bị tác giả gỡ bỏ khỏi nền tảng",
            code="video_not_found",
            status_code=404,
            detail=str(exc),
        )

    # 3. Video riêng tư / Yêu cầu đăng nhập / Bản quyền
    if any(k in err_str for k in ("private", "riêng tư", "sign in", "login required", "confirm your age", "members-only", "forbidden", "403", "copyright")):
        return ExtractError(
            message="Video đang ở chế độ riêng tư, giới hạn người xem hoặc yêu cầu đăng nhập",
            code="video_private_or_restricted",
            status_code=403,
            detail=str(exc),
        )

    # 4. Bị nền tảng rate limit / CAPTCHA
    if any(k in err_str for k in ("rate limit", "too many requests", "429", "captcha", "slider", "turnstile")):
        return ExtractError(
            message="Máy chủ nền tảng tạm thời giới hạn tần suất yêu cầu (Rate Limit). Vui lòng thử lại sau vài giây",
            code="platform_rate_limited",
            status_code=429,
            detail=str(exc),
        )

    # 5. Quá hạn kết nối (Timeout)
    if any(k in err_str for k in ("timeout", "timed out", "connection reset", "connection aborted", "broken pipe")):
        return ExtractError(
            message="Thời gian kết nối đến máy chủ mạng xã hội quá hạn. Vui lòng thử lại",
            code="upstream_timeout",
            status_code=504,
            detail=str(exc),
        )

    return ExtractError(
        message="Không thể bóc dữ liệu từ URL này. Vui lòng kiểm tra link hoặc thử lại sau",
        code="extract_failed",
        status_code=400,
        detail=str(exc),
    )


# ==============================================================================
# 2. IN-MEMORY CACHE & SINGLEFLIGHT COORDINATOR
# ==============================================================================
class ExtractCoordinator:
    """Cache TTL + single-flight + giới hạn số extractor chạy đồng thời."""

    def __init__(self) -> None:
        self._cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._inflight: dict[str, Future[dict]] = {}
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(
            max(
                1,
                int(
                    os.getenv(
                        "MAX_CONCURRENT_EXTRACTS",
                        str(DEFAULT_MAX_CONCURRENT_EXTRACTS),
                    )
                ),
            )
        )

    def _purge_locked(self, now: float) -> None:
        expired = [key for key, item in self._cache.items() if item[0] <= now]
        for key in expired:
            self._cache.pop(key, None)
        max_items = max(10, int(os.getenv("EXTRACT_CACHE_MAX_ITEMS", "512")))
        while len(self._cache) >= max_items:
            self._cache.popitem(last=False)

    def run(self, key: str, producer, ttl_seconds: int) -> dict:
        now = time.time()
        with self._lock:
            self._purge_locked(now)
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return copy.deepcopy(cached[1])
            future = self._inflight.get(key)
            if future is None:
                owner = True
                future = Future()
                self._inflight[key] = future
            else:
                owner = False

        if not owner:
            try:
                wait_seconds = max(5.0, float(os.getenv("EXTRACT_SINGLEFLIGHT_WAIT_SECONDS", "70")))
                return copy.deepcopy(future.result(timeout=wait_seconds))
            except FutureTimeoutError as exc:
                raise ExtractError("Đang chờ một yêu cầu extract giống nhau quá lâu") from exc

        acquired = self._slots.acquire(
            timeout=max(1.0, float(os.getenv("EXTRACT_QUEUE_WAIT_SECONDS", "15")))
        )
        if not acquired:
            error = ExtractError("Dịch vụ đang bận, vui lòng thử lại sau")
            future.set_exception(error)
            with self._lock:
                self._inflight.pop(key, None)
            raise error

        try:
            result = producer()
            stored = copy.deepcopy(result)
            with self._lock:
                self._purge_locked(time.time())
                if ttl_seconds > 0:
                    self._cache[key] = (time.time() + ttl_seconds, stored)
            future.set_result(stored)
            return copy.deepcopy(stored)
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            self._slots.release()
            with self._lock:
                self._inflight.pop(key, None)

    def snapshot(self) -> dict:
        with self._lock:
            self._purge_locked(time.time())
            return {
                "cached": len(self._cache),
                "inflight": len(self._inflight),
                "max_concurrent": max(
                    1,
                    int(
                        os.getenv(
                            "MAX_CONCURRENT_EXTRACTS",
                            str(DEFAULT_MAX_CONCURRENT_EXTRACTS),
                        )
                    ),
                ),
            }

    def invalidate(self, key: str) -> bool:
        """Remove one cached extraction so a retry performs real provider work."""
        with self._lock:
            return self._cache.pop(key, None) is not None


extract_coordinator = ExtractCoordinator()


def invalidate_video_extract(url: str) -> bool:
    """Invalidate the cached single-video extraction for a public source URL."""
    shaped_url = validate_public_http_url(url, resolve_dns=False)
    return extract_coordinator.invalidate(f"video:0:{shaped_url}")


# ==============================================================================
# 3. METADATA HELPERS
# ==============================================================================
def _number(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _first_not_none(*values: Any) -> Any:
    return next((value for value in values if value is not None), None)


def _text_items(value: Any) -> list[str]:
    if value is None:
        return []
    raw_items = value if isinstance(value, (list, tuple, set)) else [value]
    items: list[str] = []
    seen: set[str] = set()
    for raw in raw_items:
        if isinstance(raw, dict):
            raw = raw.get("name") or raw.get("title") or raw.get("text") or ""
        text_value = str(raw or "").strip()
        if not text_value:
            continue
        key = text_value.casefold()
        if key not in seen:
            seen.add(key)
            items.append(text_value)
    return items


def _hashtags(info: dict, *texts: str) -> list[str]:
    candidates = _text_items(info.get("hashtags"))
    for text_value in texts:
        candidates.extend(re.findall(r"(?<!\w)#([\w]+)", text_value or "", flags=re.UNICODE))
    normalized = [f"#{item.lstrip('#')}" for item in candidates if item.lstrip("#")]
    return _text_items(normalized)


def _mentions(*texts: str) -> list[str]:
    candidates: list[str] = []
    for text_value in texts:
        candidates.extend(re.findall(r"(?<!\w)@([\w.]+)", text_value or "", flags=re.UNICODE))
    return _text_items([f"@{item.lstrip('@')}" for item in candidates])


def _published_at(info: dict) -> str | None:
    timestamp = _number(_first_not_none(info.get("timestamp"), info.get("release_timestamp")))
    if timestamp is not None:
        try:
            return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        except (OSError, OverflowError, ValueError):
            pass
    upload_date = str(info.get("upload_date") or info.get("release_date") or "").strip()
    if re.fullmatch(r"\d{8}", upload_date):
        try:
            return datetime.strptime(upload_date, "%Y%m%d").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    return None


DIRECT_CDN_HOSTS = (
    "byteoversea.com",
    "tiktokcdn.com",
    "tiktokv.com",
    "ibytedtos.com",
    "snssdk.com",
    "amemv.com",
    "fbcdn.net",
    "facebook.com",
    "twimg.com",
    "cdninstagram.com",
)


def _is_direct_cdn_url(url: str, headers: dict | None = None) -> bool:
    if not url or not url.startswith(("http://", "https://")):
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if not any(host == d or host.endswith(f".{d}") for d in DIRECT_CDN_HOSTS):
        return False
    clean_headers = headers or {}
    referer = str(clean_headers.get("Referer") or clean_headers.get("referer") or "").lower()
    if referer and ("ssstik.io" in referer or "snaptik" in referer):
        return False
    return True


def _user_metadata(info: dict) -> dict:
    raw_provider_user = info.get("_user")
    provider_user: dict = raw_provider_user if isinstance(raw_provider_user, dict) else {}
    username = str(
        provider_user.get("username")
        or info.get("uploader_id")
        or info.get("channel_handle")
        or ""
    ).strip().lstrip("@")
    display_name = str(
        provider_user.get("display_name")
        or info.get("uploader")
        or info.get("creator")
        or info.get("channel")
        or username
    ).strip()
    verified_value = provider_user.get("verified")
    if not isinstance(verified_value, bool):
        verified_value = info.get("channel_is_verified")
    if not isinstance(verified_value, bool):
        verified_value = None
    return {
        "id": str(
            provider_user.get("id")
            or info.get("channel_id")
            or info.get("uploader_id")
            or ""
        ),
        "username": username,
        "display_name": display_name,
        "avatar_url": provider_user.get("avatar_url"),
        "profile_url": provider_user.get("profile_url")
        or info.get("uploader_url")
        or info.get("channel_url"),
        "bio": str(provider_user.get("bio") or info.get("channel_description") or ""),
        "verified": verified_value,
        "followers": _number(
            _first_not_none(
                provider_user.get("followers"),
                info.get("channel_follower_count"),
            )
        ),
        "following": _number(provider_user.get("following")),
        "total_likes": _number(provider_user.get("total_likes")),
    }


def _format_score(item: dict) -> tuple:
    return (
        _number(item.get("quality")) or -1,
        _number(item.get("filesize")) or _number(item.get("filesize_approx")) or -1,
        float(item.get("tbr") or item.get("abr") or 0),
    )


def _format_kind(item: dict) -> str | None:
    has_video = str(item.get("vcodec") or "none").lower() != "none"
    has_audio = str(item.get("acodec") or "none").lower() != "none"
    if has_video and has_audio:
        return "combined"
    if has_video:
        return "video_only"
    if has_audio:
        return "audio"
    return None


def _clean_formats(info: dict, base_url: str, stream_path: str) -> list[dict]:
    raw_formats = list(info.get("formats") or [])
    if not raw_formats and info.get("url"):
        raw_formats = [info]

    grouped: dict[tuple[Any, ...], dict] = {}
    for item in raw_formats:
        if not isinstance(item, dict) or not item.get("url"):
            continue
        kind = _format_kind(item)
        if not kind:
            continue
        try:
            media_url = validate_public_http_url(item["url"], resolve_dns=False)
        except ValueError:
            continue
        ext = str(item.get("ext") or "bin").lower()
        height = _number(item.get("height"))
        key: tuple[Any, ...]
        if kind == "audio":
            key = (kind, ext)
        else:
            key = (kind, height or str(item.get("format_note") or "unknown"), ext)
        current = grouped.get(key)
        if current is None or _format_score(item) > _format_score(current):
            candidate = dict(item)
            candidate["url"] = media_url
            grouped[key] = candidate

    selected = list(grouped.values())
    selected.sort(
        key=lambda item: (
            1 if _format_kind(item) == "audio" else 0,
            -(_number(item.get("height")) or 0),
            1 if _format_kind(item) == "video_only" else 0,
            str(item.get("ext") or ""),
        )
    )
    selected = selected[: max(1, int(os.getenv("MAX_EXTRACT_FORMATS", "30")))]

    # Facebook commonly exposes its highest quality renditions as separate
    # video and audio streams. Keep the direct/progressive formats untouched,
    # but pair every video-only rendition with the best available audio so the
    # delivery layer can mux both tracks into one downloadable MP4.
    source_platform = detect_video_platform(
        str(info.get("_source_url") or info.get("webpage_url") or "")
    )
    best_audio = None
    if source_platform == "facebook":
        audio_candidates = [item for item in grouped.values() if _format_kind(item) == "audio"]
        if audio_candidates:
            best_audio = max(audio_candidates, key=_format_score)

    formats: list[dict] = []
    validated_media_hosts: set[tuple[str, str, int | None]] = set()
    for item in selected:
        try:
            parsed_media = urlparse(item["url"])
            media_host_key = (parsed_media.scheme, parsed_media.hostname or "", parsed_media.port)
            validate_public_http_url(
                item["url"],
                resolve_dns=media_host_key not in validated_media_hosts,
            )
            validated_media_hosts.add(media_host_key)
        except ValueError:
            continue
        kind = _format_kind(item)
        ext = str(item.get("ext") or "bin").lower()
        height = _number(item.get("height"))
        abr = _number(item.get("abr"))
        merge_audio = kind == "video_only" and best_audio is not None
        audio_url = str(best_audio.get("url") or "") if best_audio else ""
        if kind == "audio":
            label = f"Audio {abr}kbps" if abr else "Audio"
            public_type = "audio"
        else:
            label = f"{height}p" if height else str(item.get("format_note") or "Video")
            if kind == "video_only" and not merge_audio:
                label += " (video only)"
            public_type = "video"

        output_ext = "mp4" if merge_audio else ext
        common_headers = info.get("http_headers") or {}
        allow_direct_cdn_redirects = os.getenv(
            "ALLOW_DIRECT_CDN_REDIRECTS", "false"
        ).lower() in {"1", "true", "yes"}
        is_direct = (
            allow_direct_cdn_redirects
            and not merge_audio
            and _is_direct_cdn_url(item["url"], item.get("http_headers"))
        )
        token = token_store.issue(
            "stream",
            {
                "url": item["url"],
                "mirrors": [
                    str(mirror).strip()
                    for mirror in (item.get("mirrors") or [item["url"]])
                    if str(mirror).strip()
                ][:8],
                "audio_url": audio_url if merge_audio else "",
                "source_url": str(
                    info.get("_source_url") or info.get("webpage_url") or ""
                ),
                "provider": str(info.get("_link_provider") or "yt-dlp"),
                "can_redirect": is_direct,
                "headers": {
                    **common_headers,
                    **(item.get("http_headers") or {}),
                },
                "audio_headers": {
                    **common_headers,
                    **((best_audio or {}).get("http_headers") or {}),
                },
                "title": str(info.get("title") or "download"),
                "ext": output_ext,
            },
        )
        formats.append(
            {
                "label": label,
                "type": public_type,
                "ext": output_ext,
                "filesize": (
                    (_number(item.get("filesize")) or _number(item.get("filesize_approx")) or 0)
                    + (
                        _number((best_audio or {}).get("filesize"))
                        or _number((best_audio or {}).get("filesize_approx"))
                        or 0
                    )
                    if merge_audio
                    else _number(item.get("filesize")) or _number(item.get("filesize_approx"))
                )
                or None,
                "download_url": f"{base_url}{stream_path}?t={quote(token)}",
                "stream_url": f"{base_url}{stream_path}?t={quote(token)}",
                "format_id": str(item.get("format_id") or ""),
                "height": height,
                "has_video": kind in {"combined", "video_only"},
                "has_audio": kind in {"combined", "audio"} or merge_audio,
            }
        )
    return formats


# ==============================================================================
# 4. CORE SERVICES (SINGLE VIDEO, CHANNEL, BATCH)
# ==============================================================================
def _extract_raw(url: str, *, flat_playlist: bool = False, limit: int | None = None) -> dict:
    shaped_url = validate_public_http_url(url, resolve_dns=False)
    cache_key = f"{'channel' if flat_playlist else 'video'}:{limit or 0}:{shaped_url}"
    ttl = max(
        0,
        int(
            os.getenv(
                "CHANNEL_CACHE_TTL_SECONDS" if flat_playlist else "EXTRACT_CACHE_TTL_SECONDS",
                "120" if flat_playlist else "90",
            )
        ),
    )

    def _produce() -> dict:
        clean_url = validate_public_http_url(shaped_url, resolve_dns=True)
        try:
            if flat_playlist:
                channel_info = default_link_providers.extract_channel(clean_url, limit=limit or 30)
                if channel_info is not None:
                    info = channel_info
                else:
                    options: dict[str, Any] = {
                        "quiet": True,
                        "no_warnings": True,
                        "skip_download": True,
                        "extract_flat": "in_playlist",
                        "playlistend": limit or 30,
                        "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
                        "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
                    }
                    if "tiktok.com" in clean_url.lower() or detect_video_platform(clean_url) == "tiktok":
                        options["http_headers"] = get_random_mobile_headers()
                    apply_ytdlp_access_options(options, clean_url)
                    with yt_dlp.YoutubeDL(options) as ydl:
                        info = ydl.extract_info(clean_url, download=False)
            else:
                info = default_link_providers.extract(clean_url)
        except LinkProviderError as exc:
            raise classify_extract_error(exc, clean_url) from exc
        except Exception as exc:
            raise classify_extract_error(exc, clean_url) from exc
        if not isinstance(info, dict):
            raise ExtractError("Máy chủ không trả về cấu trúc dữ liệu hợp lệ", code="invalid_response", status_code=502)
        return info

    return extract_coordinator.run(cache_key, _produce, ttl)


def extract_video(
    url: str,
    base_url: str | None = None,
    stream_path: str = "/api/stream",
) -> dict:
    """Bóc tách video đơn lẻ và tạo link stream proxy an toàn."""
    resolved_base_url = (
        (base_url or os.getenv("PUBLIC_BASE_URL") or os.getenv("BACKEND_API_BASE_URL") or "https://download.meohd.io.vn")
        .strip()
        .rstrip("/")
    )
    import core.lightweight_api as _api
    extract_raw_fn = getattr(_api, "_extract_raw", _extract_raw)
    info = extract_raw_fn(url)
    info["_source_url"] = url
    if info.get("_type") in {"playlist", "multi_video"}:
        raise ExtractError("URL này là channel/playlist; hãy dùng /api/channel")
    if not stream_path.startswith("/"):
        raise ExtractError("Đường dẫn stream nội bộ không hợp lệ")
    formats = _clean_formats(info, resolved_base_url, stream_path)
    primary = next(
        (item for item in formats if item["has_video"] and item["has_audio"]),
        next((item for item in formats if item["has_video"]), None),
    )
    if primary is None:
        raise ExtractError("Không tìm thấy link video trực tiếp")
    title = str(info.get("title") or info.get("fulltitle") or "")
    description = str(info.get("description") or "")
    caption = str(info.get("caption") or description or title)
    content = description or caption or title
    user = _user_metadata(info)
    return {
        "video_id": str(info.get("id") or ""),
        "webpage_url": str(info.get("webpage_url") or url),
        "title": title,
        "caption": caption,
        "description": description,
        "content": content,
        "hashtags": _hashtags(info, title, caption, description),
        "mentions": _mentions(title, caption, description),
        "tags": _text_items(info.get("tags")),
        "user": user,
        "thumbnail": info.get("thumbnail"),
        "duration": _number(info.get("duration")),
        "published_at": _published_at(info),
        "source": str(info.get("extractor_key") or info.get("extractor") or "generic").lower(),
        "platform": detect_video_platform(url),
        "provider": str(info.get("_link_provider") or "yt-dlp"),
        "author": user["display_name"],
        "views": _number(info.get("view_count")),
        "engagement": {
            "views": _number(info.get("view_count")),
            "likes": _number(info.get("like_count")),
            "comments": _number(info.get("comment_count")),
            "shares": _number(
                _first_not_none(info.get("repost_count"), info.get("share_count"))
            ),
            "favorites": _number(info.get("favorite_count")),
            "downloads": _number(info.get("download_count")),
        },
        "download_url": primary["download_url"],
        "stream_url": primary["stream_url"],
        "formats": formats,
    }


def _entry_url(entry: dict) -> str:
    for field in ("webpage_url", "original_url", "url"):
        value = str(entry.get(field) or "").strip()
        if value.startswith(("http://", "https://")):
            return value
    extractor = str(entry.get("ie_key") or entry.get("extractor_key") or "").lower()
    entry_id = str(entry.get("id") or "").strip()
    if "youtube" in extractor and entry_id:
        return f"https://www.youtube.com/watch?v={entry_id}"
    if "tiktok" in extractor and entry_id:
        uploader = str(entry.get("uploader") or entry.get("uploader_id") or "").strip().lstrip("@")
        if uploader:
            return f"https://www.tiktok.com/@{uploader}/video/{entry_id}"
        return f"https://www.tiktok.com/video/{entry_id}"
    return ""


def extract_channel(url: str, limit: int = 30) -> dict:
    """Quét danh sách N video mới nhất từ Channel/Profile/Playlist."""
    import core.lightweight_api as _api
    extract_raw_fn = getattr(_api, "_extract_raw", _extract_raw)
    info = extract_raw_fn(url, flat_playlist=True, limit=limit)
    entries = info.get("entries") or []
    if not entries:
        raise ExtractError(
            "Không tìm thấy video công khai nào trên kênh này",
            code="channel_empty",
            status_code=404,
            detail="Extractor trả về channel nhưng không có entries",
        )

    items: list[dict] = []
    for raw_entry in entries:
        if len(items) >= limit or not isinstance(raw_entry, dict):
            break
        item_url = _entry_url(raw_entry)
        if not item_url:
            continue
        thumbnail = raw_entry.get("thumbnail")
        if not thumbnail and raw_entry.get("thumbnails"):
            thumbnail = raw_entry["thumbnails"][-1].get("url")

        raw_title = str(raw_entry.get("title") or "")
        raw_desc = str(raw_entry.get("description") or "")
        caption = raw_desc or raw_title
        channel_name = str(
            raw_entry.get("channel")
            or raw_entry.get("uploader")
            or info.get("uploader")
            or info.get("channel")
            or info.get("title")
            or ""
        )
        uploader_username = str(
            raw_entry.get("uploader") or raw_entry.get("uploader_id") or ""
        ).strip().lstrip("@")

        items.append(
            {
                "id": str(raw_entry.get("id") or ""),
                "url": item_url,
                "title": raw_title,
                "caption": caption,
                "description": raw_desc,
                "hashtags": _hashtags(raw_entry, raw_title, raw_desc),
                "author": channel_name,
                "author_username": uploader_username,
                "channel": channel_name,
                "thumbnail": thumbnail,
                "duration": _number(raw_entry.get("duration")),
                "views": _number(raw_entry.get("view_count")),
                "likes": _number(raw_entry.get("like_count")),
                "comments": _number(raw_entry.get("comment_count")),
                "shares": _number(raw_entry.get("repost_count")),
                "published_at": _published_at(raw_entry),
            }
        )

    if not items:
        raise ExtractError(
            "Downloader không tạo được URL video hợp lệ từ dữ liệu kênh",
            code="invalid_channel_response",
            status_code=502,
            detail="Channel entries không chứa URL hoặc metadata video hợp lệ",
        )

    return {
        "source": str(info.get("extractor_key") or info.get("extractor") or "generic").lower(),
        "channel_title": str(info.get("title") or info.get("uploader") or ""),
        "channel_url": str(info.get("webpage_url") or url),
        "count": len(items),
        "items": items,
    }


def extract_batch(
    urls: list[str],
    max_workers: int,
    base_url: str,
    stream_path: str = "/api/stream",
) -> dict:
    """Bóc link nhiều URL song song; không tải, ghi file hoặc upload storage."""
    clean_urls = list(dict.fromkeys(str(url).strip() for url in urls if str(url).strip()))
    downloaded: list[dict] = []
    failed: list[dict] = []

    def _task(item_url: str) -> tuple[str, dict]:
        import core.lightweight_api as _api
        extract_fn = getattr(_api, "extract_video", extract_video)
        return item_url, extract_fn(item_url, base_url, stream_path=stream_path)

    workers = max(1, min(int(max_workers), 10, len(clean_urls)))
    remaining_urls = iter(clean_urls)
    pending: dict[Future, str] = {}

    def _submit_next() -> bool:
        try:
            item_url = next(remaining_urls)
        except StopIteration:
            return False
        pending[_batch_executor.submit(_task, item_url)] = item_url
        return True

    for _ in range(workers):
        if not _submit_next():
            break

    while pending:
        completed, _ = wait(tuple(pending), return_when=FIRST_COMPLETED)
        for future in completed:
            item_url = pending.pop(future)
            try:
                _, result = future.result()
                downloaded.append({"success": True, "source_url": item_url, **result})
            except ExtractError as exc:
                logger.warning(
                    "batch extraction failed host=%s code=%s error_type=%s",
                    urlparse(item_url).hostname or "unknown",
                    exc.code,
                    type(exc).__name__,
                    exc_info=exc,
                )
                failed.append(
                    {
                        "url": item_url,
                        "code": exc.code,
                        "error": exc.message,
                    }
                )
            except Exception as exc:  # noqa: BLE001 - batch reports per-item failures.
                logger.exception(
                    "batch extraction failed host=%s error_type=%s",
                    urlparse(item_url).hostname or "unknown",
                    type(exc).__name__,
                )
                failed.append(
                    {
                        "url": item_url,
                        "code": "extract_failed",
                        "error": "Không thể bóc dữ liệu từ URL này. Vui lòng thử lại sau",
                    }
                )
            _submit_next()

    return {
        "success": bool(downloaded),
        "total_requested": len(clean_urls),
        "total_downloaded": len(downloaded),
        "total_failed": len(failed),
        "downloaded": downloaded,
        "failed": failed,
    }


def extract_runtime_snapshot() -> dict:
    return {
        **extract_coordinator.snapshot(),
        "delivery_token_backend": token_store.backend_name(),
        "delivery_token_store": token_store.healthcheck(),
        "providers": default_link_providers.snapshot(),
        "youtube_access": ytdlp_access_snapshot(),
    }
