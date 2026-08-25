import copy
import logging
import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, TimeoutError as FutureTimeoutError
from datetime import datetime, timezone
from typing import Any

import yt_dlp

from core.providers import LinkProviderError, default_link_providers
from core.security import detect_video_platform, validate_public_http_url
from core.user_agents import get_random_mobile_headers
from core.ytdlp_options import apply_ytdlp_access_options

logger = logging.getLogger(__name__)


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


class ChannelCoordinator:
    """Quản lý cache kênh 120s và singleflight lock chống cào dồn dập."""

    def __init__(self) -> None:
        self._cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
        self._inflight: dict[str, Future] = {}
        self._lock = threading.Lock()

    def run(self, key: str, producer, ttl_seconds: int = 120) -> dict:
        now = time.time()
        with self._lock:
            expired = [k for k, item in self._cache.items() if item[0] <= now]
            for k in expired:
                self._cache.pop(k, None)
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
                return copy.deepcopy(future.result(timeout=60))
            except FutureTimeoutError:
                raise RuntimeError("Quá hạn chờ yêu cầu quét kênh đang chạy")

        try:
            result = producer()
            stored = copy.deepcopy(result)
            with self._lock:
                if ttl_seconds > 0:
                    self._cache[key] = (time.time() + ttl_seconds, stored)
            future.set_result(stored)
            return copy.deepcopy(stored)
        except Exception as exc:
            future.set_exception(exc)
            raise
        finally:
            with self._lock:
                self._inflight.pop(key, None)


channel_coordinator = ChannelCoordinator()


def extract_channel(url: str, limit: int = 30) -> dict:
    """Bóc tách danh sách N video mới nhất từ Channel/Profile/Playlist."""
    import core.lightweight_api as _api
    info = _api._extract_raw(url, flat_playlist=True, limit=limit)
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
