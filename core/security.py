import ipaddress
import os
import re
import socket
from collections.abc import Iterable
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler

TIKTOK_HOSTS = (
    "tiktok.com",
)
DOUYIN_HOSTS = (
    "douyin.com",
    "iesdouyin.com",
)
YOUTUBE_HOSTS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
)
FACEBOOK_HOSTS = (
    "facebook.com",
    "fb.watch",
    "fb.me",
    "fb.com",
)
VIDEO_HOSTS = TIKTOK_HOSTS + DOUYIN_HOSTS + FACEBOOK_HOSTS + YOUTUBE_HOSTS
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}


def resolve_client_ip(
    peer_host: str,
    *,
    cf_connecting_ip: str = "",
    x_forwarded_for: str = "",
    trust_proxy_headers: bool | None = None,
) -> str:
    """Return a stable public client IP without trusting proxy headers by default."""
    if trust_proxy_headers is None:
        trust_proxy_headers = os.getenv("TRUST_PROXY_HEADERS", "false").strip().lower() in {
            "1",
            "true",
            "yes",
        }
    if not trust_proxy_headers:
        return str(peer_host or "unknown")

    candidates = [cf_connecting_ip]
    candidates.extend(part.strip() for part in x_forwarded_for.split(","))
    for candidate in candidates:
        try:
            address = ipaddress.ip_address(str(candidate or "").strip())
        except ValueError:
            continue
        if address.is_global:
            return address.compressed
    return str(peer_host or "unknown")


def detect_video_platform(value: str) -> str:
    """Nhận diện platform từ hostname để kiểm tra contract trước khi gọi provider."""
    for platform, hosts in (
        ("tiktok", TIKTOK_HOSTS),
        ("douyin", DOUYIN_HOSTS),
        ("facebook", FACEBOOK_HOSTS),
        ("youtube", YOUTUBE_HOSTS),
    ):
        if url_matches_hosts(value, hosts):
            return platform
    return "generic"


def _host_matches(hostname: str, allowed_hosts: Iterable[str]) -> bool:
    host = (hostname or "").lower().rstrip(".")
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in allowed_hosts)


def url_matches_hosts(value: str, allowed_hosts: Iterable[str]) -> bool:
    parsed = urlparse(str(value or "").strip())
    return parsed.scheme in {"http", "https"} and _host_matches(
        parsed.hostname or "", allowed_hosts
    )


def validate_public_video_url(
    value: str,
    *,
    resolve_dns: bool = False,
    allowed_hosts: Iterable[str] | None = None,
) -> str:
    """Kiểm tra tính an toàn của URL đầu vào, chặn ký tự độc và SSRF."""
    raw = str(value or "").strip()
    match = re.search(r"https?://[^\s<>\"'{}|\\^`]+", raw)
    if match:
        raw = match.group(0).rstrip(".,;!?:")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL video phải dùng giao thức http/https và có hostname hợp lệ")
    if parsed.username or parsed.password:
        raise ValueError("URL video không được chứa thông tin đăng nhập")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("URL video không được trỏ tới hostname nội bộ")
    try:
        direct_ip = ipaddress.ip_address(host)
    except ValueError:
        direct_ip = None
    if direct_ip is not None and not direct_ip.is_global:
        raise ValueError("URL video không được trỏ tới địa chỉ mạng nội bộ")
    if allowed_hosts and not _host_matches(parsed.hostname, allowed_hosts):
        raise ValueError(f"Domain không thuộc danh sách cho phép: {parsed.hostname}")
    if resolve_dns:
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
        except OSError as exc:
            raise ValueError("Không phân giải được hostname video") from exc
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global:
                raise ValueError("Hostname video trỏ tới địa chỉ mạng nội bộ (SSRF)")
    return raw


def validate_public_http_url(value: str, *, resolve_dns: bool = True) -> str:
    """Xác thực URL CDN media trả về chỉ trỏ tới IP mạng công cộng."""
    raw = str(value or "").strip()
    match = re.search(r"https?://[^\s<>\"'{}|\\^`]+", raw)
    if match:
        raw = match.group(0).rstrip(".,;!?:")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("URL media phải dùng http/https và có hostname hợp lệ")
    if parsed.username or parsed.password:
        raise ValueError("URL media không được chứa thông tin đăng nhập")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTNAMES or host.endswith((".local", ".internal", ".localhost")):
        raise ValueError("URL media không được trỏ tới hostname nội bộ")
    try:
        direct_ip = ipaddress.ip_address(host)
    except ValueError:
        direct_ip = None
    if direct_ip is not None and not direct_ip.is_global:
        raise ValueError("URL media không được trỏ tới địa chỉ mạng nội bộ")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise ValueError("URL media có port không hợp lệ") from exc
    if resolve_dns:
        try:
            addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, port)}
        except OSError as exc:
            raise ValueError("Không phân giải được hostname media") from exc
        if not addresses:
            raise ValueError("Hostname media không có địa chỉ IP")
        for address in addresses:
            if not ipaddress.ip_address(address).is_global:
                raise ValueError("Hostname media trỏ tới địa chỉ mạng nội bộ")
    return raw


class PublicNetworkRedirectHandler(HTTPRedirectHandler):
    """Từ chối redirect từ CDN trỏ vào mạng nội bộ."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_http_url(newurl, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class VideoHostRedirectHandler(HTTPRedirectHandler):
    """Chỉ cho phép redirect trong danh sách domain hợp lệ."""
    def __init__(self, allowed_hosts: Iterable[str]):
        super().__init__()
        self.allowed_hosts = tuple(allowed_hosts)

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_video_url(newurl, allowed_hosts=self.allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)
