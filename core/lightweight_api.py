import binascii
import copy
import json
import logging
import mimetypes
import os
import re
import secrets
import struct
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeoutError, as_completed
from datetime import datetime, timezone
from typing import Any, BinaryIO, Callable, Dict, Iterable, Iterator, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, build_opener

import yt_dlp

try:
    from redis import Redis
    from redis.exceptions import RedisError
except ImportError:  # Lite image intentionally runs without Redis.
    Redis = None

    class RedisError(Exception):
        pass

from core.http_download import DownloadTooLargeError, max_download_bytes
from core.link_providers import LinkProviderError, default_link_providers
from core.security import PublicNetworkRedirectHandler, validate_public_http_url


logger = logging.getLogger(__name__)


class ExtractError(RuntimeError):
    pass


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
            max(1, int(os.getenv("MAX_CONCURRENT_EXTRACTS", "4")))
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
    """Kho token TTL dùng Redis khi có, RAM khi chạy bản lite/local."""

    def __init__(self, redis_url: Optional[str] = None) -> None:
        self._items: OrderedDict[str, tuple[float, str, dict]] = OrderedDict()
        self._use_counts: dict[str, int] = {}
        self._lock = threading.Lock()
        self._redis_url = (
            os.getenv("REDIS_URL", "").strip()
            if redis_url is None
            else str(redis_url).strip()
        )
        self._redis = None
        self._redis_suspended_until = 0.0
        if self._redis_url and Redis is not None:
            self._redis = Redis.from_url(
                self._redis_url,
                socket_connect_timeout=2,
                socket_timeout=2,
                health_check_interval=30,
                decode_responses=True,
            )

    @staticmethod
    def _redis_key(token: str) -> str:
        return f"video-downloader:delivery-token:{token}"

    def _purge(self, now: float) -> None:
        expired = [token for token, item in self._items.items() if item[0] <= now]
        for token in expired:
            self._items.pop(token, None)
            self._use_counts.pop(token, None)
        max_items = max(100, int(os.getenv("LIGHTWEIGHT_TOKEN_CACHE_SIZE", "10000")))
        while len(self._items) >= max_items:
            self._items.popitem(last=False)

    def issue(self, kind: str, payload: dict, ttl_seconds: Optional[int] = None) -> str:
        ttl = ttl_seconds or max(60, int(os.getenv("LIGHTWEIGHT_TOKEN_TTL_SECONDS", "900")))
        token = secrets.token_urlsafe(18)
        if self._redis is not None:
            try:
                if time.monotonic() < self._redis_suspended_until:
                    raise RedisError("token store connection is cooling down")
                serialized = json.dumps(
                    {"kind": kind, "payload": payload},
                    ensure_ascii=False,
                    separators=(",", ":"),
                    default=str,
                )
                self._redis.setex(self._redis_key(token), ttl, serialized)
                return token
            except RedisError as exc:
                self._redis_suspended_until = time.monotonic() + 30
                if os.getenv("TOKEN_STORE_REDIS_REQUIRED", "false").lower() in {
                    "true",
                    "1",
                    "yes",
                }:
                    raise ExtractError("Không thể tạo link tải do Redis gián đoạn") from exc
                logger.warning("Redis token store unavailable; using process memory: %s", exc)
        with self._lock:
            self._purge(time.time())
            self._items[token] = (time.time() + ttl, kind, payload)
            self._use_counts[token] = 0
        return token

    @staticmethod
    def _redis_use_key(token: str) -> str:
        return f"video-downloader:delivery-token-uses:{token}"

    def get(self, token: str, expected_kind: str) -> dict:
        clean = str(token or "").strip()
        if not clean:
            raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
        if self._redis is not None:
            try:
                if time.monotonic() < self._redis_suspended_until:
                    raise RedisError("token store connection is cooling down")
                raw = self._redis.get(self._redis_key(clean))
                if raw:
                    item = json.loads(raw)
                    if item.get("kind") != expected_kind or not isinstance(
                        item.get("payload"), dict
                    ):
                        raise InvalidTokenError("Token không đúng loại")
                    return dict(item["payload"])
            except InvalidTokenError:
                raise
            except (RedisError, json.JSONDecodeError, TypeError) as exc:
                self._redis_suspended_until = time.monotonic() + 30
                if os.getenv("TOKEN_STORE_REDIS_REQUIRED", "false").lower() in {
                    "true",
                    "1",
                    "yes",
                }:
                    raise InvalidTokenError("Không thể đọc link tải do Redis gián đoạn") from exc
                logger.warning("Redis token lookup unavailable; checking process memory: %s", exc)
        with self._lock:
            now = time.time()
            self._purge(now)
            item = self._items.get(clean)
            if item is None or item[1] != expected_kind:
                raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
            self._items.move_to_end(clean)
            return dict(item[2])

    def reserve_use(self, token: str, expected_kind: str, max_uses: int) -> dict:
        """Đọc token và giữ một lượt dùng; Redis INCR bảo đảm an toàn khi nhiều worker."""
        clean = str(token or "").strip()
        payload = self.get(clean, expected_kind)
        limit = int(max_uses)
        if limit <= 0:
            return payload

        if self._redis is not None:
            try:
                token_key = self._redis_key(clean)
                if self._redis.exists(token_key):
                    use_key = self._redis_use_key(clean)
                    count = int(self._redis.incr(use_key))
                    if count == 1:
                        ttl = int(self._redis.ttl(token_key))
                        if ttl > 0:
                            self._redis.expire(use_key, ttl)
                        else:
                            self._redis.delete(use_key)
                            raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
                    if count > limit:
                        raise TokenUseLimitError("Link tải đã vượt quá số lượt sử dụng")
                    return payload
            except InvalidTokenError:
                raise
            except (RedisError, TypeError, ValueError) as exc:
                if os.getenv("TOKEN_STORE_REDIS_REQUIRED", "false").lower() in {
                    "true",
                    "1",
                    "yes",
                }:
                    raise InvalidTokenError("Không thể xác thực lượt tải do Redis gián đoạn") from exc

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
        return "redis" if self._redis is not None else "memory"


token_store = ExpiringTokenStore()
extract_coordinator = ExtractCoordinator()
_stream_slots = threading.BoundedSemaphore(
    max(1, int(os.getenv("MAX_CONCURRENT_STREAMS", "8")))
)


def acquire_stream_slot() -> bool:
    return _stream_slots.acquire(
        timeout=max(0.0, float(os.getenv("STREAM_QUEUE_WAIT_SECONDS", "2")))
    )


def release_stream_slot() -> None:
    _stream_slots.release()


def _ydl_options(*, flat_playlist: bool = False, limit: Optional[int] = None) -> dict:
    options: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "socket_timeout": max(5, int(os.getenv("EXTRACT_SOCKET_TIMEOUT_SECONDS", "15"))),
        "retries": max(0, int(os.getenv("YTDLP_RETRIES", "3"))),
        "extract_flat": "in_playlist" if flat_playlist else False,
        "noplaylist": not flat_playlist,
    }
    if limit:
        options["playlistend"] = limit
    cookie_file = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    if cookie_file and os.path.isfile(cookie_file):
        options["cookiefile"] = cookie_file
    return options


def _extract_raw(url: str, *, flat_playlist: bool = False, limit: Optional[int] = None) -> dict:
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
                with yt_dlp.YoutubeDL(_ydl_options(flat_playlist=True, limit=limit)) as ydl:
                    info = ydl.extract_info(clean_url, download=False)
            else:
                info = default_link_providers.extract(clean_url)
        except LinkProviderError as exc:
            raise ExtractError(f"Không thể bóc dữ liệu từ URL này: {exc}") from exc
        except Exception as exc:
            raise ExtractError(f"Không thể bóc dữ liệu từ URL này: {exc}") from exc
        if not isinstance(info, dict):
            raise ExtractError("Extractor không trả về dữ liệu hợp lệ")
        return info

    return extract_coordinator.run(cache_key, _produce, ttl)


def _number(value: Any) -> Optional[int]:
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


def _published_at(info: dict) -> Optional[str]:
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


def _format_kind(item: dict) -> Optional[str]:
    has_video = str(item.get("vcodec") or "none").lower() != "none"
    has_audio = str(item.get("acodec") or "none").lower() != "none"
    if has_video and has_audio:
        return "combined"
    if has_video:
        return "video_only"
    if has_audio:
        return "audio"
    return None


def _clean_formats(info: dict, base_url: str) -> list[dict]:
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
                "download_url": f"{base_url}/api/stream?t={quote(token)}",
                "stream_url": f"{base_url}/api/stream?t={quote(token)}",
                "format_id": str(item.get("format_id") or ""),
                "height": height,
                "has_video": kind in {"combined", "video_only"},
                "has_audio": kind in {"combined", "audio"},
            }
        )
    return formats


def extract_video(url: str, base_url: str) -> dict:
    info = _extract_raw(url)
    if info.get("_type") in {"playlist", "multi_video"}:
        raise ExtractError("URL này là channel/playlist; hãy dùng /api/channel")
    formats = _clean_formats(info, base_url.rstrip("/"))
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


def extract_batch(urls: list[str], max_workers: int, base_url: str) -> dict:
    """Bóc link nhiều URL song song; không tải, ghi file hoặc upload storage."""
    clean_urls = list(dict.fromkeys(str(url).strip() for url in urls if str(url).strip()))
    downloaded: list[dict] = []
    failed: list[dict] = []

    def _task(item_url: str) -> tuple[str, dict]:
        return item_url, extract_video(item_url, base_url)

    workers = max(1, min(int(max_workers), 10, len(clean_urls)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(_task, item_url): item_url for item_url in clean_urls}
        for future in as_completed(futures):
            item_url = futures[future]
            try:
                _, result = future.result()
                downloaded.append({"success": True, "source_url": item_url, **result})
            except Exception as exc:
                failed.append({"url": item_url, "error": str(exc)})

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
        "providers": default_link_providers.snapshot(),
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
        items.append(
            {
                "url": item_url,
                "title": str(raw_entry.get("title") or ""),
                "thumbnail": thumbnail,
            }
        )
    return {
        "source": str(info.get("extractor_key") or info.get("extractor") or "generic").lower(),
        "count": len(items),
        "items": items,
    }


def create_zip_token(urls: list[str], quality: str, base_url: str) -> dict:
    token = token_store.issue(
        "zip",
        {"urls": list(dict.fromkeys(urls)), "quality": quality},
        ttl_seconds=max(60, int(os.getenv("ZIP_TOKEN_TTL_SECONDS", "900"))),
    )
    return {"token": token, "url": f"{base_url.rstrip('/')}/api/zip?t={quote(token)}"}


def reserve_zip_target(token: str) -> dict:
    return token_store.reserve_use(
        token,
        "zip",
        max(1, int(os.getenv("MAX_ZIP_REQUESTS_PER_TOKEN", "2"))),
    )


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


def _allowed_upstream_headers(headers: dict, range_header: Optional[str]) -> dict:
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
    range_header: Optional[str] = None,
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
    on_close: Optional[Callable[[], None]] = None,
) -> Iterator[bytes]:
    streamed = 0
    byte_limit = max_download_bytes()
    try:
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            streamed += len(chunk)
            if streamed > byte_limit:
                raise DownloadTooLargeError("Video vượt quá giới hạn dung lượng")
            yield chunk
    finally:
        response.close()
        if on_close is not None:
            on_close()


def _safe_filename(title: str, ext: str, index: int) -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(title or "")).strip(" ._")
    clean = re.sub(r"\s+", " ", clean)[:120] or f"video_{index}"
    safe_ext = re.sub(r"[^a-zA-Z0-9]", "", str(ext or "mp4"))[:10] or "mp4"
    return f"{index:03d}_{clean}.{safe_ext}"


def _select_zip_format(info: dict, quality: str) -> dict:
    candidates = [
        item
        for item in (info.get("formats") or [info])
        if isinstance(item, dict) and item.get("url") and _format_kind(item)
    ]
    if quality == "audio":
        preferred = [item for item in candidates if _format_kind(item) == "audio"]
        if not preferred:
            preferred = [item for item in candidates if _format_kind(item) == "combined"]
    else:
        preferred = [item for item in candidates if _format_kind(item) == "combined"]
        if quality.isdigit():
            max_height = int(quality)
            preferred = [item for item in preferred if (_number(item.get("height")) or 0) <= max_height]
        if not preferred:
            preferred = [item for item in candidates if _format_kind(item) == "video_only"]
            if quality.isdigit():
                max_height = int(quality)
                preferred = [item for item in preferred if (_number(item.get("height")) or 0) <= max_height]
    if not preferred:
        raise ExtractError("Không tìm thấy format phù hợp")
    return max(preferred, key=lambda item: ((_number(item.get("height")) or 0), _format_score(item)))


def _dos_time(value: Optional[datetime] = None) -> tuple[int, int]:
    current = value or datetime.now()
    year = min(2107, max(1980, current.year))
    dos_time = (current.hour << 11) | (current.minute << 5) | (current.second // 2)
    dos_date = ((year - 1980) << 9) | (current.month << 5) | current.day
    return dos_time, dos_date


def _remote_response(media_url: str, headers: dict):
    validate_public_http_url(media_url, resolve_dns=True)
    allowed_headers = {
        key: str(value)
        for key, value in (headers or {}).items()
        if str(key).lower() in {"user-agent", "referer", "origin", "accept", "cookie"}
    }
    request = Request(media_url, headers=allowed_headers)
    opener = build_opener(PublicNetworkRedirectHandler())
    return opener.open(request, timeout=max(10, int(os.getenv("ZIP_UPSTREAM_TIMEOUT_SECONDS", "30"))))


def iter_streaming_zip(token: str, reserved_payload: Optional[dict] = None) -> Iterator[bytes]:
    payload = reserved_payload if reserved_payload is not None else reserve_zip_target(token)
    urls = payload.get("urls") or []
    quality = str(payload.get("quality") or "best")
    central_records: list[tuple[bytes, int, int, int, int]] = []
    used_names: set[str] = set()
    offset = 0
    max_item_bytes = max(1, int(os.getenv("MAX_VIDEO_SIZE_MB", "1024"))) * 1024 * 1024
    max_total_bytes = max(1, int(os.getenv("MAX_ZIP_TOTAL_MB", "2048"))) * 1024 * 1024
    total_media_bytes = 0
    failures: list[str] = []

    for index, source_url in enumerate(urls, start=1):
        try:
            info = _extract_raw(source_url)
            selected = _select_zip_format(info, quality)
            media_url = validate_public_http_url(selected["url"], resolve_dns=False)
            ext = str(selected.get("ext") or ("m4a" if quality == "audio" else "mp4"))
            filename = _safe_filename(str(info.get("title") or ""), ext, index)
            if filename.lower() in used_names:
                filename = _safe_filename(f"{info.get('title') or 'video'}_{index}", ext, index)
            used_names.add(filename.lower())
            headers = {**(info.get("http_headers") or {}), **(selected.get("http_headers") or {})}
            response = _remote_response(media_url, headers)
            declared = _number(response.headers.get("Content-Length"))
            if declared is None or declared <= 0:
                response.close()
                failures.append(f"{source_url}: nguồn không cung cấp Content-Length")
                continue
            if declared > max_item_bytes or total_media_bytes + declared > max_total_bytes:
                response.close()
                failures.append(f"{source_url}: video vượt giới hạn dung lượng ZIP")
                continue
        except Exception as exc:
            failures.append(f"{source_url}: {type(exc).__name__}")
            continue

        filename_bytes = filename.encode("utf-8")
        flags = 0x0808  # UTF-8 + data descriptor
        dos_time, dos_date = _dos_time()
        local_offset = offset
        local_header = struct.pack(
            "<I5H3I2H",
            0x04034B50,
            20,
            flags,
            0,
            dos_time,
            dos_date,
            0,
            0,
            0,
            len(filename_bytes),
            0,
        ) + filename_bytes
        yield local_header
        offset += len(local_header)

        crc = 0
        item_size = 0
        try:
            remaining = declared
            while remaining > 0:
                chunk = response.read(min(64 * 1024, remaining))
                if not chunk:
                    raise UpstreamStreamError(
                        f"Nguồn video kết thúc sớm ({item_size}/{declared} byte)",
                        status_code=502,
                    )
                crc = binascii.crc32(chunk, crc) & 0xFFFFFFFF
                item_size += len(chunk)
                total_media_bytes += len(chunk)
                offset += len(chunk)
                remaining -= len(chunk)
                yield chunk
        finally:
            response.close()

        descriptor = struct.pack("<IIII", 0x08074B50, crc, item_size, item_size)
        yield descriptor
        offset += len(descriptor)
        central_records.append((filename_bytes, crc, item_size, local_offset, (dos_date << 16) | dos_time))
        if total_media_bytes >= max_total_bytes:
            break

    if failures:
        filename_bytes = b"gendownload-errors.txt"
        error_body = ("\n".join(failures) + "\n").encode("utf-8")
        flags = 0x0808
        dos_time, dos_date = _dos_time()
        local_offset = offset
        local_header = struct.pack(
            "<I5H3I2H",
            0x04034B50,
            20,
            flags,
            0,
            dos_time,
            dos_date,
            0,
            0,
            0,
            len(filename_bytes),
            0,
        ) + filename_bytes
        yield local_header
        offset += len(local_header)
        crc = binascii.crc32(error_body) & 0xFFFFFFFF
        yield error_body
        offset += len(error_body)
        descriptor = struct.pack(
            "<IIII",
            0x08074B50,
            crc,
            len(error_body),
            len(error_body),
        )
        yield descriptor
        offset += len(descriptor)
        central_records.append(
            (
                filename_bytes,
                crc,
                len(error_body),
                local_offset,
                (dos_date << 16) | dos_time,
            )
        )

    central_start = offset
    for filename_bytes, crc, item_size, local_offset, packed_date_time in central_records:
        dos_date = packed_date_time >> 16
        dos_time = packed_date_time & 0xFFFF
        central_header = struct.pack(
            "<I6H3I5H2I",
            0x02014B50,
            20,
            20,
            0x0808,
            0,
            dos_time,
            dos_date,
            crc,
            item_size,
            item_size,
            len(filename_bytes),
            0,
            0,
            0,
            0,
            0,
            local_offset,
        ) + filename_bytes
        yield central_header
        offset += len(central_header)

    central_size = offset - central_start
    count = len(central_records)
    yield struct.pack(
        "<I4H2IH",
        0x06054B50,
        0,
        0,
        count,
        count,
        central_size,
        central_start,
        0,
    )
