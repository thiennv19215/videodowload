"""Native TikTok Web metadata and media URL provider.

This is intentionally limited to one post: resolve the share URL, call
TikTok's own ``/api/item/detail/`` endpoint, parse ``playAddr``/
``downloadAddr`` and return the CDN mirrors to the existing stream layer.
No SSSTik/TikWM/yt-dlp call is made here.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import random
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from curl_cffi import requests

from core.providers.base import BaseProvider, ProviderError
from core.security import TIKTOK_HOSTS, url_matches_hosts, validate_public_http_url

logger = logging.getLogger(__name__)

_UA = os.getenv(
    "TIKTOK_NATIVE_USER_AGENT",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
)
_ENDPOINT = "https://www.tiktok.com/api/item/detail/"
_STANDARD_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_CUSTOM_B64 = "u09tbS3UvgDEe6r-ZVMXzLpsAohTn7mdINQlW412GqBjfYiyk8JORCF5/xKHwacP"
_TO_CUSTOM = str.maketrans(_STANDARD_B64, _CUSTOM_B64)
_MASK32 = 0xFFFFFFFF
_INIT = (1196819126, 600974999, 3863347763, 1451689750)
_ENC_A = (103, 1, None, 2, 1)
_ENC_B = (102, 0, 165, 1, 0)


def _escape(value: str) -> str:
    result: list[str] = []
    for char in value:
        if char == " ":
            result.append("%20")
        elif char in {'"', "<", ">", "`", "#"}:
            result.append("%{:02X}".format(ord(char)))
        elif " " < char <= "~":
            result.append(char)
        else:
            result.extend("%{:02X}".format(byte) for byte in char.encode())
    return "".join(result)


def _query(pairs: Iterable[tuple[str, str]]) -> str:
    return "&".join(f"{_escape(str(k))}={_escape(str(v))}" for k, v in pairs)


def _hash_state(text: str) -> int:
    value = 2166136260
    for byte in text.encode():
        step = ((value ^ byte) * 16777619) & _MASK32
        value = (step + (step * 32 & _MASK32)) & _MASK32
    return value


def _field(text: str, config: tuple[int, int, int | None, int, int]) -> bytes:
    xor_base, add_base, pre_xor, rotate, post_add = config
    size = max(len(text) + 2, 6)
    result = bytearray(size)
    for index, char in enumerate(text):
        value = (ord(char) ^ (xor_base + index)) & _MASK32
        value = (value + add_base + (170 & index)) % 256
        if pre_xor is not None:
            value ^= pre_xor
        value = ((value << rotate) | (value >> (8 - rotate))) & 0xFF
        result[index] = ((value ^ 187) + post_add) % 256
    for index in range(len(text), size - 2):
        result[index] = (221 + index) & 0xFF
    result[-2:] = bytes((0, len(text)))
    return bytes(result)


def _pack(fields: Mapping[int, bytes], lead_count: bool = False) -> bytes:
    body = b"".join(bytes((key, 0, len(value))) + value for key, value in sorted(fields.items()))
    return bytes((len(fields),)) + body if lead_count else body


def _round(state: list[int], a: int, b: int, c: int, d: int) -> None:
    state[a] = (state[a] + state[b]) & _MASK32
    state[d] = ((state[d] ^ state[a]) << 16 | (state[d] ^ state[a]) >> 16) & _MASK32
    state[c] = (state[c] + state[d]) & _MASK32
    state[b] = ((state[b] ^ state[c]) << 12 | (state[b] ^ state[c]) >> 20) & _MASK32
    state[a] = (state[a] + state[b]) & _MASK32
    state[d] = ((state[d] ^ state[a]) << 8 | (state[d] ^ state[a]) >> 24) & _MASK32
    state[c] = (state[c] + state[d]) & _MASK32
    state[b] = ((state[b] ^ state[c]) << 7 | (state[b] ^ state[c]) >> 25) & _MASK32


def _keystream(state: Sequence[int], rounds: int) -> list[int]:
    work = list(state)
    done = 0
    while done < rounds:
        for args in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15)):
            _round(work, *args)
        done += 1
        if done >= rounds:
            break
        for args in ((0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 12, 13), (3, 4, 13, 14)):
            _round(work, *args)
        done += 1
    return [(work[index] + state[index]) & _MASK32 for index in range(16)]


def _crypt(key: Sequence[int], rounds: int, payload: bytes) -> bytes:
    state = [*_INIT, *(word & _MASK32 for word in key)]
    words = [
        int.from_bytes(payload[offset : offset + 4].ljust(4, b"\0"), "little")
        for offset in range(0, len(payload), 4)
    ]
    offset = 0
    while offset + 16 < len(words):
        block = _keystream(state, rounds)
        state[12] = (state[12] + 1) & _MASK32
        for index in range(16):
            words[offset + index] ^= block[index]
        offset += 16
    block = _keystream(state, rounds)
    for index in range(len(words) - offset):
        words[offset + index] ^= block[index]
    return b"".join(word.to_bytes(4, "little") for word in words)[: len(payload)]


def _seal(payload: bytes, key: Sequence[int]) -> str:
    rounds = (sum(word & 0xF for word in key) & 0xF) + 5
    ciphertext = _crypt(key, rounds, payload)
    raw_key = b"".join(int(word).to_bytes(4, "little") for word in key)
    position = (sum(raw_key) + sum(ciphertext)) % (len(ciphertext) + 1)
    raw = bytes((0x4B,)) + ciphertext[:position] + raw_key + ciphertext[position:]
    return base64.b64encode(raw).decode().translate(_TO_CUSTOM)


def _sign(pairs: list[tuple[str, str]], user_agent: str, *, ms_token: str = "") -> str:
    now = int(time.time())
    nonce = int(time.time() * 1_000_000) & _MASK32
    nonce2 = (~nonce) & _MASK32
    query = _query(pairs)
    rng = random.Random()

    dyno_fields = {
        0x21: _field("1", _ENC_B), 0x22: _field("1", _ENC_B), 0x23: _field("0", _ENC_A),
        0x24: _field(str(((now >> 16) ^ (nonce >> 16) ^ now ^ nonce) & 0xFFFF | (65 << 16)), _ENC_A),
        0x25: _field("1", _ENC_A), 0x26: _field("65", _ENC_A), 0x27: _field(str(now), _ENC_A),
        0x28: _field("0", _ENC_A), 0x29: _field("0", _ENC_A), 0x2A: _field("5.3.2", _ENC_A),
        0x2B: _hash_state("").to_bytes(4, "big"), 0x2C: _field("-1", _ENC_A),
        0x2D: _field("0", _ENC_A), 0x2E: _hash_state(query).to_bytes(4, "big"),
        0x2F: _field("1", _ENC_A), 0x30: _hash_state(user_agent).to_bytes(4, "big"),
        0x31: _field("2.0.0.561", _ENC_A), 0x32: _field("0", _ENC_A), 0x33: _field("0", _ENC_A),
        0x34: _field(str(nonce), _ENC_A), 0x35: _field("www.tiktok.com/", _ENC_A),
        0x36: _field("8", _ENC_A), 0x37: _field("0", _ENC_A), 0x38: (0xC46CE353).to_bytes(4, "big"),
    }
    dyno_fields[0x20] = _field("0", _ENC_A)
    checksum = 0
    for value in dyno_fields.values():
        checksum ^= value[1]
    dyno_fields[0x20] = _field(str(checksum), _ENC_B)
    dyno = _seal(_pack(dyno_fields), [rng.getrandbits(32) for _ in range(12)])
    sealed_query = f"{query}&X-Dynosaur={dyno}&msToken={ms_token}"
    qmd5 = hashlib.md5(sealed_query.encode()).hexdigest().encode()
    amd5 = hashlib.md5(user_agent.encode()).hexdigest().encode()
    bmd5 = hashlib.md5(b"").hexdigest().encode()
    mixed = ((now >> 16) ^ (nonce >> 16) ^ now ^ nonce) & 0xFFFF | (65 << 16)
    covered: list[int | str] = [0, 65, 8, qmd5.decode(), hashlib.md5(b"").hexdigest(), amd5.decode(), now, 0, nonce, "5.3.2", "2.0.0.561", 1, 1, 1, mixed, nonce2]
    first = 0xFFFFFFFF
    for value in covered:
        first ^= (int.from_bytes(str(value).encode()[:4], "big") if isinstance(value, str) else value) & _MASK32
    second = 0xFFFFFFFF ^ first
    # The second fold is mode 1: strings contribute zero, while the first
    # checksum itself is included as the final integer field.
    second = 0xFFFFFFFF
    for value in [*covered, first]:
        second ^= (0 if isinstance(value, str) else value) & _MASK32
    gnarly_fields = {
        0: second.to_bytes(4, "big"), 1: (65).to_bytes(2, "big"), 2: (8).to_bytes(2, "big"),
        3: qmd5, 4: bmd5, 5: amd5, 6: now.to_bytes(4, "big"), 8: nonce.to_bytes(4, "big"),
        9: b"5.3.2", 10: b"2.0.0.561", 11: (1).to_bytes(2, "big"), 12: (1).to_bytes(2, "big"),
        13: (1).to_bytes(2, "big"), 14: mixed.to_bytes(4, "big"), 15: nonce2.to_bytes(4, "big"),
        16: first.to_bytes(4, "big"),
    }
    gnarly = _seal(_pack(gnarly_fields, lead_count=True), [rng.getrandbits(32) for _ in range(12)])
    return f"{sealed_query}&X-Bogus=1&X-Gnarly={gnarly}"


def _first(mapping: Mapping, *keys: str) -> object:
    for key in keys:
        value = mapping.get(key)
        if value not in (None, "", []):
            return value
    return None


def _urls(value: object) -> list[str]:
    if isinstance(value, str):
        return [value] if value.startswith(("http://", "https://")) else []
    if isinstance(value, Mapping):
        result: list[str] = []
        for key in ("urlList", "url_list", "urls"):
            result.extend(_urls(value.get(key)))
        return result
    if isinstance(value, list):
        return [item for entry in value for item in _urls(entry)]
    return []


def _find_item(payload: object) -> Mapping | None:
    if isinstance(payload, Mapping):
        for key in ("itemStruct", "itemInfo"):
            value = payload.get(key)
            if isinstance(value, Mapping):
                item = value.get("itemStruct") if key == "itemInfo" else value
                if isinstance(item, Mapping):
                    return item
        for value in payload.values():
            found = _find_item(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _find_item(value)
            if found:
                return found
    return None


class _TikTokMediaUnavailable(RuntimeError):
    """The post metadata exists but TikTok omitted every playable stream."""


_BROWSER_LOCK = threading.Lock()
_MIN_BROWSER_VIDEO_BYTES = 64 * 1024


def _browser_candidate(value: object) -> bool:
    """Keep only likely video CDN resources from a browser page."""
    if not isinstance(value, str) or not value.startswith(("http://", "https://")):
        return False
    lowered = value.lower()
    if any(ext in lowered for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg", ".css", ".js")):
        return False
    return any(
        host in lowered
        for host in ("tiktokcdn.com", "tiktokv.com", "tiktok.com", "byteoversea.com", "ibytedtos.com")
    )


def _payload_media_urls(value: object) -> list[str]:
    """Extract media fields from JSON captured by the browser."""
    found: list[str] = []
    if isinstance(value, Mapping):
        for key in ("playAddr", "downloadAddr", "playUrl", "downloadUrl", "urlList", "UrlList"):
            for candidate in _urls(value.get(key)):
                if _browser_candidate(candidate):
                    found.append(candidate)
        for child in value.values():
            found.extend(_payload_media_urls(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_payload_media_urls(child))
    return list(dict.fromkeys(found))


def _player_media_urls(value: object) -> list[str]:
    """Convert TikTok's player subtitle redirect into the full MP4 stream.

    The public player API may omit ``video_info.url_list`` when downloads are
    disabled, but it still exposes a signed ``aweme/v1/play`` URL for the
    caption track. The same signed endpoint returns the complete MP4 when
    requested with the player format instead of WebVTT.
    """
    found: list[str] = []
    if isinstance(value, Mapping):
        caption_infos = value.get("caption_infos")
        if isinstance(caption_infos, list):
            for caption in caption_infos:
                if not isinstance(caption, Mapping):
                    continue
                for candidate in _urls(caption.get("url_list") or caption.get("urlList")):
                    parsed = urlsplit(candidate)
                    if not parsed.path.endswith("/aweme/v1/play/"):
                        continue
                    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
                    if not query.get("video_id"):
                        continue
                    query["format"] = "mp4"
                    query["source"] = "SmartPlayer"
                    found.append(
                        urlunsplit(
                            (
                                parsed.scheme,
                                parsed.netloc,
                                parsed.path,
                                urlencode(query),
                                parsed.fragment,
                            )
                        )
                    )
        for child in value.values():
            found.extend(_player_media_urls(child))
    elif isinstance(value, list):
        for child in value:
            found.extend(_player_media_urls(child))
    return list(dict.fromkeys(found))


@dataclass
class _TikTokIdentity:
    name: str
    user_agent: str
    cookies: dict[str, str]
    proxy: str = ""
    device_id: str = ""
    cooldown_until: float = 0.0
    failures: int = 0
    session: object | None = None

    def available(self, now: float) -> bool:
        return now >= self.cooldown_until

    def client(self):
        if self.session is None:
            session = requests.Session(impersonate="chrome131")
            if self.cookies:
                session.cookies.update(self.cookies)
            self.session = session
            # A cookie-less identity is bootstrapped once, like the guest
            # identities in the reference project. Cookies stay inside this
            # identity and are never placed in the returned media payload.
            if not self.cookies:
                session.get(
                    "https://www.tiktok.com/",
                    headers={"User-Agent": self.user_agent, "Accept-Language": "en-US,en;q=0.9"},
                    timeout=10,
                    **({"proxy": self.proxy} if self.proxy else {}),
                )
                self.cookies = {str(key): str(value) for key, value in session.cookies.items()}
        return self.session

    def fail(self, *, permanent: bool = False) -> None:
        self.failures += 1
        seconds = float(os.getenv("TIKTOK_IDENTITY_COOLDOWN_SECONDS", "30"))
        if permanent:
            seconds *= 4
        self.cooldown_until = time.time() + max(1.0, seconds)


class _TikTokIdentityPool:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cursor = 0
        self._identities = self._load()

    @staticmethod
    def _load() -> list[_TikTokIdentity]:
        raw = os.getenv("TIKTOK_IDENTITIES_JSON", "").strip()
        specs: list[Mapping] = []
        if raw:
            try:
                decoded = json.loads(raw)
                if isinstance(decoded, list):
                    specs = [entry for entry in decoded if isinstance(entry, Mapping)]
            except json.JSONDecodeError:
                logger.warning("TIKTOK_IDENTITIES_JSON không hợp lệ; dùng guest identities")
        if not specs:
            count = max(1, min(8, int(os.getenv("TIKTOK_IDENTITY_COUNT", "3"))))
            specs = [{} for _ in range(count)]
        identities: list[_TikTokIdentity] = []
        for index, spec in enumerate(specs, 1):
            cookies = spec.get("cookies") or {}
            identities.append(
                _TikTokIdentity(
                    name=str(spec.get("name") or f"guest-{index}"),
                    user_agent=str(spec.get("user_agent") or _UA),
                    cookies={str(key): str(value) for key, value in cookies.items()} if isinstance(cookies, Mapping) else {},
                    proxy=str(spec.get("proxy") or ""),
                    device_id=str(spec.get("device_id") or random.randint(10**18, 10**19 - 1)),
                )
            )
        return identities

    def next(self) -> _TikTokIdentity:
        with self._lock:
            now = time.time()
            for _ in range(len(self._identities)):
                identity = self._identities[self._cursor % len(self._identities)]
                self._cursor = (self._cursor + 1) % len(self._identities)
                if identity.available(now):
                    return identity
            # If all are cooling down, use the least recently failed one. The
            # request is still bounded and the next call can rotate again.
            return min(self._identities, key=lambda item: item.cooldown_until)

    def snapshot(self) -> list[dict[str, object]]:
        return [
            {"name": item.name, "failures": item.failures, "cooldown_until": item.cooldown_until}
            for item in self._identities
        ]


class TikTokNativeProvider(BaseProvider):
    name = "tiktok-native"
    platform = "tiktok"
    parallel_group = "tiktok-direct"
    _identity_pool = _TikTokIdentityPool()

    def can_handle(self, url: str) -> bool:
        enabled = os.getenv("ENABLE_TIKTOK_PROVIDER", "true").lower() in {"1", "true", "yes"}
        return enabled and url_matches_hosts(url, TIKTOK_HOSTS)

    def _canonical(self, url: str) -> str:
        try:
            response = requests.get(url, headers={"User-Agent": _UA}, impersonate="chrome131", timeout=8)
            resolved = response.url
            match = re.search(r"https?://(?:www\.)?tiktok\.com/@[^/]+/video/\d{15,25}", resolved)
            if match:
                return match.group(0)
            # TikTok sometimes redirects non-browser clients to /@/video/0.
            # oEmbed still exposes the real author and post id for that share URL.
            oembed = requests.get(
                "https://www.tiktok.com/oembed",
                params={"url": url},
                headers={"User-Agent": _UA, "Accept": "application/json"},
                impersonate="chrome131",
                timeout=8,
            )
            data = oembed.json()
            author = str(data.get("author_unique_id") or "").strip()
            post_id = str(data.get("embed_product_id") or "").strip()
            if author and post_id.isdigit():
                return f"https://www.tiktok.com/@{author}/video/{post_id}"
            for candidate in re.findall(
                r"https://www\.tiktok\.com/@[A-Za-z0-9_.-]+/video/\d{15,25}",
                html.unescape(str(data.get("html") or "")),
            ):
                return candidate
        except Exception as exc:  # noqa: BLE001
            logger.debug("TikTok short-link resolve failed: %s", exc)
        return url

    def _request_item(
        self,
        video_id: str,
        identity: _TikTokIdentity,
        *,
        require_media: bool = True,
    ) -> Mapping:
        client = identity.client()
        pairs = [
            ("aid", "1988"), ("app_language", "en"), ("app_name", "tiktok_web"),
            ("browser_language", "en-US"), ("browser_name", "Mozilla"), ("browser_online", "true"),
            ("browser_platform", "Win32"), ("browser_version", "5.0 (Windows)"), ("channel", "tiktok_web"),
            ("cookie_enabled", "true"), ("device_id", identity.device_id),
            ("device_platform", "web_pc"), ("focus_state", "true"), ("from_page", "user"),
            ("history_len", "4"), ("is_fullscreen", "false"), ("is_page_visible", "true"),
            ("language", "en"), ("os", "windows"), ("priority_region", "US"), ("referer", ""),
            ("region", "US"), ("root_referer", "https://www.tiktok.com/"), ("screen_height", "1080"),
            ("screen_width", "1920"), ("tz_name", "America/Los_Angeles"), ("webcast_language", "en"),
            ("itemId", video_id),
        ]
        ms_token = str(identity.cookies.get("msToken") or identity.cookies.get("ms_token") or "")
        signed = _sign(pairs, identity.user_agent, ms_token=ms_token)
        response = client.get(
            f"{_ENDPOINT}?{signed}",
            headers={"User-Agent": identity.user_agent, "Referer": "https://www.tiktok.com/", "Origin": "https://www.tiktok.com", "Accept": "application/json"},
            timeout=max(8, int(os.getenv("TIKTOK_NATIVE_TIMEOUT_SECONDS", "20"))),
            **({"proxy": identity.proxy} if identity.proxy else {}),
        )
        if response.status_code >= 400 or not response.content:
            raise ProviderError(f"TikTok native API trả HTTP {response.status_code} hoặc body rỗng")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderError("TikTok native API trả JSON không hợp lệ") from exc
        item = _find_item(payload)
        if not item:
            identity.fail(permanent=True)
            raise ProviderError("TikTok native API không trả itemStruct; identity bị risk-control")
        video = item.get("video") if isinstance(item.get("video"), Mapping) else {}
        media_urls = list(dict.fromkeys(
            _urls(_first(video, "playAddr", "downloadAddr"))
            + _urls(video.get("downloadAddr"))
            + [url for entry in (video.get("bitrateInfo") or []) if isinstance(entry, Mapping) for url in _urls(entry.get("PlayAddr") or entry.get("playAddr") or entry.get("UrlList") or entry.get("urlList"))]
        ))
        if not media_urls and require_media:
            raise _TikTokMediaUnavailable("TikTok native API không có playAddr/downloadAddr")
        return item

    def _browser_media_urls(
        self,
        canonical: str,
        identity: _TikTokIdentity,
        *,
        expected_size: int | None = None,
    ) -> list[str]:
        """Use a real Chromium page as a TikTok-only media fallback.

        TikTok sometimes returns the post metadata from ``/api/item/detail/``
        but withholds the CDN fields from the API caller. The browser player
        can still receive the signed media request, so capture only the media
        URLs created by that page and keep the identity's cookies in memory.
        """
        if os.getenv("TIKTOK_BROWSER_ENABLED", "true").lower() not in {"1", "true", "yes"}:
            return []
        executable = os.getenv("TIKTOK_BROWSER_EXECUTABLE", "").strip()
        if not executable:
            executable = shutil.which("chromium") or shutil.which("chromium-browser") or ""
        if not executable:
            logger.warning("TikTok browser fallback skipped: Chromium executable not found")
            return []
        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright
        except ImportError:
            logger.warning("TikTok browser fallback skipped: Playwright is not installed")
            return []

        timeout_ms = max(8, int(os.getenv("TIKTOK_BROWSER_TIMEOUT_SECONDS", "25"))) * 1000
        candidates: list[str] = []
        candidate_scores: dict[str, tuple[int, int]] = {}
        profile_dir = tempfile.mkdtemp(prefix="tiktok-browser-", dir="/tmp")
        runtime_home = os.path.join(profile_dir, "home")
        runtime_config = os.path.join(profile_dir, "config")
        runtime_cache = os.path.join(profile_dir, "cache")
        os.makedirs(runtime_home, exist_ok=True)
        os.makedirs(runtime_config, exist_ok=True)
        os.makedirs(runtime_cache, exist_ok=True)
        browser_env = os.environ.copy()
        browser_env.update(
            {
                # The service image is read-only outside mounted state/cache
                # paths. Chromium's crash reporter otherwise exits before the
                # Playwright context is created when it tries to use /home.
                "HOME": runtime_home,
                "XDG_CONFIG_HOME": runtime_config,
                "XDG_CACHE_HOME": runtime_cache,
            }
        )
        with _BROWSER_LOCK:
            try:
                with sync_playwright() as playwright:
                    context = playwright.chromium.launch_persistent_context(
                        profile_dir,
                        headless=True,
                        executable_path=executable,
                        env=browser_env,
                        user_agent=identity.user_agent,
                        locale="en-US",
                        timezone_id="America/Los_Angeles",
                        viewport={"width": 1920, "height": 1080},
                        extra_http_headers={
                            "Accept-Language": "en-US,en;q=0.9",
                            "Referer": "https://www.tiktok.com/",
                        },
                        args=[
                            "--no-sandbox",
                            "--disable-dev-shm-usage",
                            "--disable-blink-features=AutomationControlled",
                            "--disable-background-networking",
                            "--disable-crash-reporter",
                            "--no-first-run",
                            "--no-default-browser-check",
                        ],
                    )
                    browser_cookies = [
                        {
                            "name": str(name),
                            "value": str(value),
                            "domain": ".tiktok.com",
                            "path": "/",
                        }
                        for name, value in identity.cookies.items()
                        if str(name) and str(value)
                    ]
                    if browser_cookies:
                        context.add_cookies(browser_cookies)
                    page = context.new_page()

                    def capture_response(response) -> None:
                        request = response.request
                        response_url = response.url
                        content_type = str(response.headers.get("content-type") or "").lower()
                        if "/player/api/v1/items" in response_url and "json" in content_type:
                            try:
                                player_urls = _player_media_urls(response.json())
                            except Exception:  # noqa: BLE001 - player metadata is best effort.
                                player_urls = []
                            for player_url in player_urls:
                                candidate_scores[player_url] = max(
                                    candidate_scores.get(player_url, (0, 0)),
                                    (3, expected_size or 0),
                                )
                                candidates.append(player_url)
                        is_video_response = content_type.startswith("video/")
                        if is_video_response and _browser_candidate(response_url):
                            try:
                                content_length = int(response.headers.get("content-length") or 0)
                            except (TypeError, ValueError):
                                content_length = 0
                            # TikTok's subtitle endpoints are sometimes mislabeled as
                            # video/mp4, but are only a few KB and contain WebVTT. The
                            # actual player response is much larger. Do not call
                            # response.body() here: for an active fetch/media stream
                            # Playwright can expose the headers while the body is still
                            # being consumed, causing the real video to be discarded.
                            if 0 < content_length < _MIN_BROWSER_VIDEO_BYTES:
                                return
                            if (
                                content_length > 0
                                and expected_size
                                and content_length < max(
                                    _MIN_BROWSER_VIDEO_BYTES,
                                    int(expected_size * 0.35),
                                )
                            ):
                                # A signed preview/related clip can be a valid
                                # MP4 but still be much smaller than the post's
                                # media advertised by item/detail. Never expose
                                # that clip as the requested post.
                                return
                            host_priority = 2 if "v16-webapp-prime.tiktok.com" in response_url else 1
                            candidate_scores[response_url] = max(
                                candidate_scores.get(response_url, (0, 0)),
                                (host_priority, content_length),
                            )
                            candidates.append(response_url)
                            return

                    page.on("response", capture_response)
                    browser_targets = [canonical]
                    video_match = re.search(r"/video/(\d{15,25})", canonical)
                    if video_match:
                        browser_targets.insert(
                            0,
                            f"https://www.tiktok.com/player/v1/{video_match.group(1)}?music_info=1&description=1",
                        )
                    for browser_target in browser_targets:
                        try:
                            page.goto(browser_target, wait_until="domcontentloaded", timeout=timeout_ms)
                            page.wait_for_timeout(min(8000, max(2500, timeout_ms // 3)))
                        except PlaywrightTimeoutError:
                            logger.info("TikTok browser page timed out after DOM load: %s", browser_target)
                        if candidates:
                            break

                    try:
                        dom_urls = page.evaluate(
                            """() => {
                                const media = Array.from(document.querySelectorAll('video, audio, source'))
                                    .flatMap((node) => [node.currentSrc, node.src]);
                                return media;
                        }"""
                        )
                        if isinstance(dom_urls, list):
                            candidates.extend(value for value in dom_urls if isinstance(value, str))
                    except Exception:  # noqa: BLE001 - DOM inspection is best effort.
                        pass

                    for cookie in context.cookies("https://www.tiktok.com"):
                        name = str(cookie.get("name") or "")
                        value = str(cookie.get("value") or "")
                        if name and value:
                            identity.cookies[name] = value
                    context.close()
            except Exception as exc:  # noqa: BLE001 - fallback must not break native extraction.
                logger.warning(
                    "TikTok browser fallback failed: %s: %s",
                    type(exc).__name__,
                    str(exc)[:300],
                )
                return []
            finally:
                shutil.rmtree(profile_dir, ignore_errors=True)

        unique_candidates = list(dict.fromkeys(value for value in candidates if _browser_candidate(value)))
        unique_candidates.sort(
            key=lambda value: candidate_scores.get(value, (0, 0)),
            reverse=True,
        )
        return unique_candidates[:8]

    def extract(self, url: str) -> dict:
        canonical = self._canonical(url)
        video_match = re.search(r"/video/(\d{15,25})", canonical)
        if not video_match:
            raise ProviderError("Không xác định được TikTok video_id từ link")
        video_id = video_match.group(1)
        failures: list[str] = []
        item: Mapping | None = None
        selected_identity: _TikTokIdentity | None = None
        browser_urls: list[str] = []
        for _ in range(len(self._identity_pool._identities)):
            identity = self._identity_pool.next()
            try:
                item = self._request_item(video_id, identity)
                selected_identity = identity
                break
            except _TikTokMediaUnavailable as exc:
                identity.fail()
                try:
                    # The native response still contains metadata. Re-read it
                    # without requiring media, then let Chromium observe the
                    # player request made by the same identity.
                    item = self._request_item(video_id, identity, require_media=False)
                    video_meta = item.get("video") if isinstance(item.get("video"), Mapping) else {}
                    raw_size = video_meta.get("size")
                    try:
                        expected_size = int(raw_size) if raw_size else None
                    except (TypeError, ValueError):
                        expected_size = None
                    browser_urls = self._browser_media_urls(
                        canonical,
                        identity,
                        expected_size=expected_size,
                    )
                    if browser_urls:
                        selected_identity = identity
                        break
                    item = None
                except Exception as browser_exc:  # noqa: BLE001 - rotate identity.
                    logger.info("TikTok browser identity %s failed: %s", identity.name, type(browser_exc).__name__)
                    item = None
                failures.append(f"{identity.name}: media unavailable")
            except Exception as exc:  # noqa: BLE001 - rotate to the next identity.
                failures.append(f"{identity.name}: {type(exc).__name__}")
                logger.warning("TikTok identity %s failed: %s", identity.name, exc)
        if item is None:
            raise ProviderError(
                "TikTok không trả URL media sau khi thử identity pool ("
                + ", ".join(failures)
                + ")"
            )
        video = item.get("video") if isinstance(item.get("video"), Mapping) else {}
        urls = browser_urls or list(dict.fromkeys(
            _urls(_first(video, "playAddr", "downloadAddr"))
            + _urls(video.get("downloadAddr"))
            + [url for entry in (video.get("bitrateInfo") or []) if isinstance(entry, Mapping) for url in _urls(entry.get("PlayAddr") or entry.get("playAddr") or entry.get("UrlList") or entry.get("urlList"))]
        ))
        if not urls:
            raise _TikTokMediaUnavailable("TikTok native API không có playAddr/downloadAddr")
        author = item.get("author") if isinstance(item.get("author"), Mapping) else {}
        stats = item.get("stats") if isinstance(item.get("stats"), Mapping) else {}
        caption = str(item.get("desc") or "").strip()
        media_headers = {"User-Agent": (selected_identity.user_agent if selected_identity else _UA), "Referer": "https://www.tiktok.com/"}
        if selected_identity and selected_identity.cookies:
            media_headers["Cookie"] = "; ".join(
                f"{name}={value}"
                for name, value in selected_identity.cookies.items()
                if str(name).strip() and str(value).strip()
            )
        formats = [{"format_id": f"tiktok-native-{index}", "format_note": "TikTok CDN", "url": value, "mirrors": urls, "ext": "mp4", "vcodec": "h264", "acodec": "aac", "http_headers": media_headers} for index, value in enumerate(urls, 1)]
        username = str(_first(author, "uniqueId", "nickname") or "")
        return {"id": video_id, "title": caption or f"TikTok Video {video_id}", "caption": caption, "description": caption, "thumbnail": (_urls(video.get("cover")) or _urls(video.get("originCover")) or [None])[0], "duration": video.get("duration"), "extractor_key": "TikTok", "uploader": str(author.get("nickname") or username), "uploader_id": username, "channel": str(author.get("nickname") or username), "channel_id": str(author.get("id") or ""), "webpage_url": canonical, "formats": formats, "view_count": stats.get("playCount"), "like_count": stats.get("diggCount"), "comment_count": stats.get("commentCount"), "share_count": stats.get("shareCount"), "_user": {"id": username, "username": username, "display_name": str(author.get("nickname") or username), "avatar_url": (_urls(author.get("avatarLarger")) or [None])[0], "profile_url": f"https://www.tiktok.com/@{username}" if username else None}, "_link_provider": self.name}
