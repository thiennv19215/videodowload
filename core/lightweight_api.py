"""
Unified Facade exporting all core services for seamless backward compatibility.

Modules:
- core.token_store: Quản lý Delivery Token trong RAM
- core.stream_proxy: Trung chuyển Stream Proxy trực tiếp không ghi đĩa
- core.channel_scanner: Quét danh sách video trong kênh/profile/playlist
- core.video_service: Bóc tách video đơn lẻ và batch download
"""

import time
from urllib.request import build_opener

from core.channel_scanner import (
    extract_channel,
)
from core.security import (
    validate_public_http_url,
)
from core.stream_proxy import (
    UpstreamStreamError,
    acquire_stream_slot,
    iter_stream_proxy,
    open_stream_proxy,
    release_stream_slot,
    stream_target,
)
from core.token_store import (
    DownloadTooLargeError,
    ExpiringTokenStore,
    InvalidTokenError,
    TokenUseLimitError,
    max_download_bytes,
    token_store,
)
from core.video_service import (
    ExtractCoordinator,
    ExtractError,
    _extract_raw,
    classify_extract_error,
    extract_batch,
    extract_coordinator,
    extract_runtime_snapshot,
    extract_video,
)

__all__ = [
    # Helpers
    "time",
    "build_opener",
    "validate_public_http_url",
    # Token
    "DownloadTooLargeError",
    "max_download_bytes",
    "InvalidTokenError",
    "TokenUseLimitError",
    "ExpiringTokenStore",
    "token_store",
    # Stream
    "UpstreamStreamError",
    "acquire_stream_slot",
    "release_stream_slot",
    "stream_target",
    "open_stream_proxy",
    "iter_stream_proxy",
    # Channel Scanner
    "extract_channel",
    # Video Service
    "ExtractError",
    "classify_extract_error",
    "ExtractCoordinator",
    "extract_coordinator",
    "_extract_raw",
    "extract_video",
    "extract_batch",
    "extract_runtime_snapshot",
]
