import copy
import logging
import mimetypes
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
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
from typing import Any, BinaryIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, build_opener

import yt_dlp

class DownloadTooLargeError(RuntimeError):
    pass


def max_download_bytes() -> int:
    return max(1, int(os.getenv("MAX_DOWNLOAD_MB", "500"))) * 1024 * 1024
from core.link_providers import LinkProviderError, default_link_providers
from core.security import (
    PublicNetworkRedirectHandler,
    detect_video_platform,
    validate_public_http_url,
)
from core.user_agents import get_random_mobile_headers
from core.ytdlp_options import apply_ytdlp_access_options, ytdlp_access_snapshot

logger = logging.getLogger(__name__)
_batch_executor = ThreadPoolExecutor(
    max_workers=max(1, int(os.getenv("MAX_GLOBAL_BATCH_WORKERS", "20"))),
    thread_name_prefix="batch-extract",
)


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

    # 1. Kênh không tồn tại / không tìm thấy user ID
    if any(k in err_str for k in ("unable to extract secondary user id", "unable to recognize tab", "user not found", "account not found", "no public videos", "không có video", "channel not found")):
        return ExtractError(
            message="Không tìm thấy kênh/tài khoản này hoặc kênh chưa có video công khai nào",
            code="channel_not_found",
            status_code=404,
            detail=str(exc),
        )

    # 2. Video không tồn tại / Đã bị xóa
    if any(k in err_str for k in ("not found", "404", "does not exist", "video unavailable", "video has been removed", "deleted", "no video found", "không tìm thấy", "unexpected response from webpage request", "provider thất bại")):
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

    # Mặc định
    return ExtractError(
        message=f"Không thể bóc dữ liệu từ URL này: {exc}",
        code="extract_failed",
        status_code=400,
        detail=str(exc),
    )


class InvalidTokenError(ValueError):
    pass


class TokenUseLimitError(InvalidTokenError):
    pass


class UpstreamStreamError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


class ExtractCoordinator:
    """Cache TTL + single-flight + giới hạn số yt-dlp extractor chạy đồng thời."""

    def __init__(self) -> None:
        self._cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._inflight: dict[str, Future] = {}
        self._lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(
            max(1, int(os.getenv("MAX_CONCURRENT_EXTRACTS", "20")))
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
            owner = future is None
            if owner:
                future = Future()
                self._inflight[key] = future

        if not owner:
            try:
                wait_seconds = max(
                    5.0,
                    float(os.getenv("EXTRACT_SINGLEFLIGHT_WAIT_SECONDS", "70")),
                )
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
                "max_concurrent": max(1, int(os.getenv("MAX_CONCURRENT_EXTRACTS", "4"))),
            }


class ExpiringTokenStore:
    """Kho token TTL trong RAM cho kiến trúc một process."""

    def __init__(self) -> None:
        self._items: OrderedDict[str, tuple[float, str, dict]] = OrderedDict()
        self._use_counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def _purge(self, now: float) -> None:
        expired = [token for token, item in self._items.items() if item[0] <= now]
        for token in expired:
            self._items.pop(token, None)
            self._use_counts.pop(token, None)
        max_items = max(100, int(os.getenv("LIGHTWEIGHT_TOKEN_CACHE_SIZE", "10000")))
        while len(self._items) >= max_items:
            self._items.popitem(last=False)

    def issue(self, kind: str, payload: dict, ttl_seconds: int | None = None) -> str:
        ttl = ttl_seconds or max(60, int(os.getenv("LIGHTWEIGHT_TOKEN_TTL_SECONDS", "900")))
        token = secrets.token_urlsafe(18)
        with self._lock:
            self._purge(time.time())
            self._items[token] = (time.time() + ttl, kind, payload)
            self._use_counts[token] = 0
        return token

    def get(self, token: str, expected_kind: str) -> dict:
        clean = str(token or "").strip()
        if not clean:
            raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
        with self._lock:
            now = time.time()
            self._purge(now)
            item = self._items.get(clean)
            if item is None or item[1] != expected_kind:
                raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
            self._items.move_to_end(clean)
            return dict(item[2])

    def reserve_use(self, token: str, expected_kind: str, max_uses: int) -> dict:
        """Đọc token và giữ một lượt dùng an toàn giữa các thread trong process."""
        clean = str(token or "").strip()
        payload = self.get(clean, expected_kind)
        limit = int(max_uses)
        if limit <= 0:
            return payload

        with self._lock:
            self._purge(time.time())
            if clean not in self._items:
                raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
            count = self._use_counts.get(clean, 0) + 1
            self._use_counts[clean] = count
            if count > limit:
                raise TokenUseLimitError("Link tải đã vượt quá số lượt sử dụng")
        return payload

    def backend_name(self) -> str:
        return "memory"

    def healthcheck(self) -> dict[str, Any]:
        return {"ok": True, "backend": "memory"}


token_store = ExpiringTokenStore()
extract_coordinator = ExtractCoordinator()
_stream_slots = threading.BoundedSemaphore(
    max(1, int(os.getenv("MAX_CONCURRENT_STREAMS", "30")))
)


def acquire_stream_slot() -> bool:
    return _stream_slots.acquire(
        timeout=max(0.0, float(os.getenv("STREAM_QUEUE_WAIT_SECONDS", "15")))
    )


def release_stream_slot() -> None:
    _stream_slots.release()


def _ydl_options(*, flat_playlist: bool = False, limit: int | None = None, url: str = "") -> dict:
    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
        "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
        "extract_flat": "in_playlist" if flat_playlist else False,
        "noplaylist": not flat_playlist,
    }
    if "tiktok.com" in str(url).lower() or detect_video_platform(url) == "tiktok":
        options["http_headers"] = get_random_mobile_headers()
    if limit:
        options["playlistend"] = limit
    return apply_ytdlp_access_options(options, url)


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
                    with yt_dlp.YoutubeDL(_ydl_options(flat_playlist=True, limit=limit, url=clean_url)) as ydl:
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


def _user_metadata(info: dict) -> dict:
    provider_user = info.get("_user") if isinstance(info.get("_user"), dict) else {}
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

    grouped: dict[tuple, dict] = {}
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

    formats: list[dict] = []
    validated_media_hosts: set[tuple[str, str, int | None]] = set()
    for item in selected:
        try:
            # Token công khai không được phép chuyển hướng browser vào mạng nội bộ.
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
        if kind == "audio":
            label = f"Audio {abr}kbps" if abr else "Audio"
            public_type = "audio"
        else:
            label = f"{height}p" if height else str(item.get("format_note") or "Video")
            if kind == "video_only":
                label += " (video only)"
            public_type = "video"

        token = token_store.issue(
            "stream",
            {
                "url": item["url"],
                "headers": {
                    **(info.get("http_headers") or {}),
                    **(item.get("http_headers") or {}),
                },
                "title": str(info.get("title") or "download"),
                "ext": ext,
            },
        )
        formats.append(
            {
                "label": label,
                "type": public_type,
                "ext": ext,
                "filesize": _number(item.get("filesize"))
                or _number(item.get("filesize_approx")),
                # Frontend chỉ nhận URL của backend; URL CDN gốc nằm trong token TTL.
                "download_url": f"{base_url}{stream_path}?t={quote(token)}",
                "stream_url": f"{base_url}{stream_path}?t={quote(token)}",
                "format_id": str(item.get("format_id") or ""),
                "height": height,
                "has_video": kind in {"combined", "video_only"},
                "has_audio": kind in {"combined", "audio"},
            }
        )
    return formats


def extract_video(
    url: str,
    base_url: str | None = None,
    stream_path: str = "/api/stream",
) -> dict:
    resolved_base_url = (
        (base_url or os.getenv("PUBLIC_BASE_URL") or os.getenv("BACKEND_API_BASE_URL") or "https://download.meohd.io.vn")
        .strip()
        .rstrip("/")
    )
    info = _extract_raw(url)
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
        # Contract đơn giản cho hầu hết client: chỉ cần đọc trường này.
        "download_url": primary["download_url"],
        "stream_url": primary["stream_url"],
        # Giữ danh sách format cho client cần chọn chất lượng/audio.
        "formats": formats,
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
        return item_url, extract_video(item_url, base_url, stream_path=stream_path)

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
            except Exception as exc:
                failed.append({"url": item_url, "error": str(exc)})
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


def extract_channel(url: str, limit: int) -> dict:
    info = _extract_raw(url, flat_playlist=True, limit=limit)
    entries = info.get("entries") or []
    items = []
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
    return {
        "source": str(info.get("extractor_key") or info.get("extractor") or "generic").lower(),
        "channel_title": str(info.get("title") or info.get("uploader") or ""),
        "channel_url": str(info.get("webpage_url") or url),
        "count": len(items),
        "items": items,
    }


def stream_target(token: str) -> dict:
    payload = token_store.reserve_use(
        token,
        "stream",
        max(1, int(os.getenv("MAX_STREAM_REQUESTS_PER_TOKEN", "8"))),
    )
    payload["url"] = validate_public_http_url(payload.get("url", ""), resolve_dns=False)
    return payload


def _safe_attachment_name(title: str, ext: str) -> tuple[str, str]:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(title or "")).strip(" ._")
    clean = re.sub(r"\s+", " ", clean)[:140] or "video"
    safe_ext = re.sub(r"[^a-zA-Z0-9]", "", str(ext or "mp4"))[:10] or "mp4"
    utf8_name = f"{clean}.{safe_ext}"
    ascii_name = re.sub(r"[^a-zA-Z0-9._-]", "_", utf8_name)[:160] or f"video.{safe_ext}"
    return ascii_name, utf8_name


def _allowed_upstream_headers(headers: dict, range_header: str | None) -> dict:
    allowed = {
        str(key): str(value)
        for key, value in (headers or {}).items()
        if str(key).lower() in {"user-agent", "referer", "origin", "accept", "cookie"}
    }
    if not any(key.lower() == "user-agent" for key in allowed):
        allowed["User-Agent"] = "Mozilla/5.0"
    if range_header:
        clean_range = str(range_header).strip()
        if not re.fullmatch(r"bytes=\d*-\d*", clean_range, flags=re.IGNORECASE):
            raise ValueError("Range không hợp lệ")
        if clean_range == "bytes=-":
            raise ValueError("Range không hợp lệ")
        allowed["Range"] = clean_range
    return allowed


def open_stream_proxy(
    token: str,
    range_header: str | None = None,
) -> tuple[BinaryIO, int, dict]:
    """Mở upstream đã ký token và chuẩn bị headers cho StreamingResponse."""
    payload = stream_target(token)
    media_url = validate_public_http_url(payload["url"], resolve_dns=True)
    request = Request(
        media_url,
        headers=_allowed_upstream_headers(payload.get("headers") or {}, range_header),
    )
    opener = build_opener(PublicNetworkRedirectHandler())
    try:
        response = opener.open(
            request,
            timeout=max(5, int(os.getenv("STREAM_UPSTREAM_TIMEOUT_SECONDS", "30"))),
        )
    except HTTPError as exc:
        if exc.code == 416:
            raise UpstreamStreamError("Khoảng byte không hợp lệ", status_code=416) from exc
        raise UpstreamStreamError(
            f"Nguồn video từ chối tải (HTTP {exc.code})",
            status_code=502,
        ) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise UpstreamStreamError("Không thể kết nối nguồn video", status_code=502) from exc

    declared_length = _number(response.headers.get("Content-Length"))
    if declared_length is not None and declared_length > max_download_bytes():
        response.close()
        raise DownloadTooLargeError("Video vượt quá giới hạn dung lượng")

    ext = str(payload.get("ext") or "mp4")
    ascii_name, utf8_name = _safe_attachment_name(payload.get("title") or "video", ext)
    content_type = (
        response.headers.get("Content-Type")
        or mimetypes.guess_type(f"file.{ext}")[0]
        or "application/octet-stream"
    )
    headers = {
        "Content-Type": content_type,
        "Content-Disposition": (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(utf8_name)}"
        ),
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Accel-Buffering": "no",
        "Access-Control-Expose-Headers": (
            "Content-Disposition, Content-Length, Content-Range, Accept-Ranges"
        ),
    }
    for header_name in ("Content-Length", "Content-Range", "Accept-Ranges", "ETag", "Last-Modified"):
        value = response.headers.get(header_name)
        if value:
            headers[header_name] = value
    status_code = int(getattr(response, "status", None) or response.getcode() or 200)
    return response, status_code, headers


def iter_stream_proxy(
    response: BinaryIO,
    on_close: Callable[[], None] | None = None,
) -> Iterator[bytes]:
    streamed = 0
    byte_limit = max_download_bytes()
    started = time.monotonic()
    max_duration = max(30.0, float(os.getenv("MAX_STREAM_DURATION_SECONDS", "900")))
    minimum_rate = max(0, int(os.getenv("MIN_STREAM_BYTES_PER_SECOND", "1024")))
    rate_grace = max(10.0, float(os.getenv("STREAM_RATE_GRACE_SECONDS", "30")))
    try:
        while True:
            elapsed = time.monotonic() - started
            if elapsed > max_duration:
                raise UpstreamStreamError("Stream vượt quá thời gian cho phép", status_code=504)
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            streamed += len(chunk)
            if streamed > byte_limit:
                raise DownloadTooLargeError("Video vượt quá giới hạn dung lượng")
            elapsed = time.monotonic() - started
            if minimum_rate and elapsed >= rate_grace and streamed / elapsed < minimum_rate:
                raise UpstreamStreamError("Nguồn video truyền dữ liệu quá chậm", status_code=504)
            yield chunk
    finally:
        response.close()
        if on_close is not None:
            on_close()
