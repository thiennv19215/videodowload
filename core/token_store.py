import os
import secrets
import threading
import time
from collections import OrderedDict
from typing import Any


class DownloadTooLargeError(RuntimeError):
    """Lỗi khi dung lượng video vượt quá mức cho phép của máy chủ."""


def max_download_bytes() -> int:
    return max(1, int(os.getenv("MAX_DOWNLOAD_MB", "500"))) * 1024 * 1024


class InvalidTokenError(ValueError):
    """Lỗi token stream không hợp lệ hoặc đã hết hạn."""


class TokenUseLimitError(InvalidTokenError):
    """Lỗi token stream đã dùng vượt quá số lần cho phép."""


class ExpiringTokenStore:
    """Kho lưu trữ Delivery Token có thời hạn (TTL) trong RAM."""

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
