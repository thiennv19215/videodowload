import logging
import mimetypes
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Generator
from typing import Any, BinaryIO
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, build_opener

from core.security import PublicNetworkRedirectHandler, validate_public_http_url

logger = logging.getLogger(__name__)

# ==============================================================================
# 1. ERRORS & CONSTANTS
# ==============================================================================
class DownloadTooLargeError(RuntimeError):
    """Lỗi khi video vượt quá dung lượng tối đa máy chủ cho phép."""


def max_download_bytes() -> int:
    return max(1, int(os.getenv("MAX_DOWNLOAD_MB", "500"))) * 1024 * 1024


class InvalidTokenError(ValueError):
    """Lỗi token stream không tồn tại hoặc đã hết hạn."""


class TokenUseLimitError(InvalidTokenError):
    """Lỗi token stream đã dùng vượt quá số lần cho phép."""


class UpstreamStreamError(RuntimeError):
    """Lỗi kết nối từ nguồn video gốc khi đang stream."""
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


# ==============================================================================
# 2. IN-MEMORY DELIVERY TOKEN STORE (TTL + MAX USES)
# ==============================================================================
class ExpiringTokenStore:
    """Kho lưu trữ Delivery Token trong RAM, tự động giải phóng khi hết hạn."""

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
            evicted_token, _ = self._items.popitem(last=False)
            self._use_counts.pop(evicted_token, None)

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

    def replace(self, token: str, expected_kind: str, payload: dict) -> None:
        """Replace a token payload while preserving its expiry and use counter."""
        clean = str(token or "").strip()
        with self._lock:
            self._purge(time.time())
            item = self._items.get(clean)
            if item is None or item[1] != expected_kind:
                raise InvalidTokenError("Token không tồn tại hoặc đã hết hạn")
            self._items[clean] = (item[0], item[1], dict(payload))
            self._items.move_to_end(clean)

    def backend_name(self) -> str:
        return "memory"

    def healthcheck(self) -> dict[str, Any]:
        return {"ok": True, "backend": "memory"}


token_store = ExpiringTokenStore()

# ==============================================================================
# 3. STREAM CONCURRENCY LIMITER & PROXY ENGINE
# ==============================================================================
_stream_slots = threading.BoundedSemaphore(
    max(1, int(os.getenv("MAX_CONCURRENT_STREAMS", "30")))
)


def acquire_stream_slot() -> bool:
    return _stream_slots.acquire(
        timeout=max(0.0, float(os.getenv("STREAM_QUEUE_WAIT_SECONDS", "15")))
    )


def release_stream_slot() -> None:
    _stream_slots.release()


def stream_target(token: str) -> dict:
    import core.lightweight_api as _api
    store = getattr(_api, "token_store", token_store)
    validate_fn = getattr(_api, "validate_public_http_url", validate_public_http_url)
    payload = store.reserve_use(
        token,
        "stream",
        max(1, int(os.getenv("MAX_STREAM_REQUESTS_PER_TOKEN", "8"))),
    )
    payload["url"] = validate_fn(payload.get("url", ""), resolve_dns=False)
    return payload


def _refresh_stream_payload(
    token: str,
    payload: dict,
    failed_url: str,
) -> dict | None:
    """Re-extract a stale media URL once and update the existing delivery token."""
    source_url = str(payload.get("source_url") or "").strip()
    if not source_url:
        return None

    try:
        import core.lightweight_api as _api

        invalidate_fn = _api.invalidate_video_extract
        extract_fn = _api.extract_video
        store = getattr(_api, "token_store", token_store)
        invalidate_fn(source_url)
        refreshed = extract_fn(
            source_url,
            "http://stream-refresh.invalid",
            stream_path="/api/stream",
        )
        refreshed_url = str(refreshed.get("download_url") or "")
        refreshed_token = parse_qs(urlparse(refreshed_url).query).get("t", [""])[0]
        if not refreshed_token:
            return None
        fresh_payload = store.get(refreshed_token, "stream")
        if fresh_payload.get("url") == failed_url:
            invalidate_fn(source_url)
            return None
        store.replace(token, "stream", fresh_payload)
        return fresh_payload
    except Exception as exc:  # noqa: BLE001 - refresh failure falls back to original error.
        logger.warning(
            "stream refresh failed provider=%s source_host=%s error_type=%s",
            payload.get("provider") or "unknown",
            urlparse(source_url).hostname or "unknown",
            type(exc).__name__,
        )
        return None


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
    """Mở kết nối tới upstream và chuẩn bị headers cho StreamingResponse (Zero Disk IO)."""
    import core.lightweight_api as _api
    validate_fn = getattr(_api, "validate_public_http_url", validate_public_http_url)
    opener_fn = getattr(_api, "build_opener", build_opener)

    payload = stream_target(token)
    opener = opener_fn(PublicNetworkRedirectHandler())
    response: Any = None
    for attempt in range(2):
        media_url = validate_fn(payload["url"], resolve_dns=True)
        request = Request(
            media_url,
            headers=_allowed_upstream_headers(payload.get("headers") or {}, range_header),
        )
        try:
            response = opener.open(
                request,
                timeout=max(5, int(os.getenv("STREAM_UPSTREAM_TIMEOUT_SECONDS", "30"))),
            )
            break
        except HTTPError as exc:
            if exc.code == 416:
                raise UpstreamStreamError("Khoảng byte không hợp lệ", status_code=416) from exc
            logger.warning(
                "upstream stream rejected status=%s host=%s provider=%s refresh_attempt=%s",
                exc.code,
                urlparse(media_url).hostname or "unknown",
                payload.get("provider") or "unknown",
                attempt,
            )
            if attempt == 0 and exc.code in {401, 403, 404, 410, 429}:
                fresh_payload = _refresh_stream_payload(token, payload, media_url)
                if fresh_payload is not None:
                    payload = fresh_payload
                    continue
            raise UpstreamStreamError(
                f"Nguồn video từ chối tải (HTTP {exc.code})",
                status_code=502,
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            logger.warning(
                "upstream stream connection failed host=%s provider=%s error_type=%s",
                urlparse(media_url).hostname or "unknown",
                payload.get("provider") or "unknown",
                type(exc).__name__,
            )
            raise UpstreamStreamError("Không thể kết nối nguồn video", status_code=502) from exc

    if response is None:  # Defensive guard; the loop either opens or raises.
        raise UpstreamStreamError("Không thể kết nối nguồn video", status_code=502)

    declared_length = int(response.headers.get("Content-Length") or 0) if response.headers.get("Content-Length", "").isdigit() else None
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
    # Do not forward Content-Length. Some social CDNs close early while still
    # advertising the original size, which makes h11 abort the response with
    # "Too little data for declared Content-Length". Chunked framing lets the
    # generator report an incomplete upstream body cleanly instead.
    for header_name in ("Content-Range", "Accept-Ranges", "ETag", "Last-Modified"):
        value = response.headers.get(header_name)
        if value:
            headers[header_name] = value
    status_code = int(getattr(response, "status", None) or response.getcode() or 200)
    return response, status_code, headers


def iter_stream_proxy(
    response: Any,
    on_close: Callable[[], None] | None = None,
) -> Generator[bytes, None, None]:
    """Stream từng chunk 256KB trực tiếp từ upstream về client với kiểm soát tốc độ và dung lượng."""
    streamed = 0
    byte_limit = max_download_bytes()
    started = time.monotonic()
    max_duration = max(30.0, float(os.getenv("MAX_STREAM_DURATION_SECONDS", "900")))
    minimum_rate = max(0, int(os.getenv("MIN_STREAM_BYTES_PER_SECOND", "1024")))
    rate_grace = max(10.0, float(os.getenv("STREAM_RATE_GRACE_SECONDS", "30")))
    raw_expected = str(getattr(response, "headers", {}).get("Content-Length") or "")
    expected_length = int(raw_expected) if raw_expected.isdigit() else None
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
        if expected_length is not None and streamed < expected_length:
            raise UpstreamStreamError(
                "Nguồn video đóng kết nối trước khi truyền đủ dữ liệu",
                status_code=502,
            )
    finally:
        response.close()
        if on_close is not None:
            on_close()
