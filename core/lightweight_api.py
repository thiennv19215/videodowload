"""
Unified Facade exporting all core services for 100% backward compatibility.
"""

import time
from urllib.request import build_opener

from core.security import validate_public_http_url
from core.service import (
    ExtractCoordinator,
    ExtractError,
    _extract_raw,
    classify_extract_error,
    extract_batch,
    extract_channel,
    extract_coordinator,
    extract_runtime_snapshot,
    extract_video,
    invalidate_video_extract,
)
from core.stream import (
    DownloadTooLargeError,
    ExpiringTokenStore,
    InvalidTokenError,
    TokenUseLimitError,
    UpstreamStreamError,
    acquire_stream_slot,
    iter_stream_proxy,
    max_download_bytes,
    open_stream_proxy,
    release_stream_slot,
    resolve_direct_redirect,
    stream_target,
    token_store,
)

__all__ = [  # noqa: RUF022 - exports are grouped by subsystem for compatibility.
    # Helpers
    "time",
    "build_opener",
    "validate_public_http_url",
    # Token & Stream
    "DownloadTooLargeError",
    "max_download_bytes",
    "InvalidTokenError",
    "TokenUseLimitError",
    "ExpiringTokenStore",
    "token_store",
    "UpstreamStreamError",
    "acquire_stream_slot",
    "release_stream_slot",
    "stream_target",
    "resolve_direct_redirect",
    "open_stream_proxy",
    "iter_stream_proxy",
    # Services
    "ExtractError",
    "classify_extract_error",
    "ExtractCoordinator",
    "extract_coordinator",
    "_extract_raw",
    "extract_video",
    "invalidate_video_extract",
    "extract_channel",
    "extract_batch",
    "extract_runtime_snapshot",
]
