import mimetypes
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from typing import BinaryIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, build_opener

from core.security import PublicNetworkRedirectHandler, validate_public_http_url
from core.token_store import DownloadTooLargeError, max_download_bytes, token_store

_stream_slots = threading.BoundedSemaphore(
    max(1, int(os.getenv("MAX_CONCURRENT_STREAMS", "30")))
)


class UpstreamStreamError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def acquire_stream_slot() -> bool:
    return _stream_slots.acquire(
        timeout=max(0.0, float(os.getenv("STREAM_QUEUE_WAIT_SECONDS", "15")))
    )


def release_stream_slot() -> None:
    _stream_slots.release()


def stream_target(token: str) -> dict:
    import core.lightweight_api as _api
    payload = _api.token_store.reserve_use(
        token,
        "stream",
        max(1, int(os.getenv("MAX_STREAM_REQUESTS_PER_TOKEN", "8"))),
    )
    payload["url"] = _api.validate_public_http_url(payload.get("url", ""), resolve_dns=False)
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
    import core.lightweight_api as _api
    payload = stream_target(token)
    media_url = _api.validate_public_http_url(payload["url"], resolve_dns=True)
    request = Request(
        media_url,
        headers=_allowed_upstream_headers(payload.get("headers") or {}, range_header),
    )
    opener = _api.build_opener(PublicNetworkRedirectHandler())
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
