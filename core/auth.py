import hmac
import json
import os
from dataclasses import dataclass

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from core.api_key_store import ApiKeyStoreError, dynamic_api_key_store
from core.rate_limit import RateLimitUnavailableError, backend_api_limiter

api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ApiKeyAuth",
    auto_error=False,
)
bearer_header = HTTPBearer(
    scheme_name="BearerAuth",
    auto_error=False,
)


@dataclass(frozen=True)
class ApiPrincipal:
    client_id: str


def _presented_key(
    x_api_key: str | None,
    authorization: str | HTTPAuthorizationCredentials | None,
) -> str:
    if x_api_key:
        return x_api_key.strip()
    if isinstance(authorization, HTTPAuthorizationCredentials):
        if authorization.scheme.lower() == "bearer":
            return authorization.credentials.strip()
        return ""
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def _require_key(
    env_name: str,
    x_api_key: str | None,
    authorization: str | HTTPAuthorizationCredentials | None,
) -> None:
    expected = os.getenv(env_name, "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail=f"Server chưa cấu hình {env_name}",
        )
    supplied = _presented_key(x_api_key, authorization)
    if not supplied or not hmac.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="API key không hợp lệ")


def _backend_keys() -> list[tuple[str, str]]:
    configured: list[tuple[str, str]] = []
    legacy = os.getenv("API_KEY", "").strip()
    if legacy:
        configured.append(("default", legacy))

    raw_json = os.getenv("BACKEND_API_KEYS_JSON", "").strip() or os.getenv(
        "PARTNER_API_KEYS_JSON", ""
    ).strip()
    if raw_json:
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=503, detail="BACKEND_API_KEYS_JSON không hợp lệ") from exc
        if not isinstance(parsed, dict):
            raise HTTPException(status_code=503, detail="BACKEND_API_KEYS_JSON phải là object")
        configured.extend(
            (str(client_id).strip(), str(secret).strip())
            for client_id, secret in parsed.items()
            if str(client_id).strip() and str(secret).strip()
        )

    raw_pairs = os.getenv("BACKEND_API_KEYS", "").strip() or os.getenv(
        "PARTNER_API_KEYS", ""
    ).strip()
    for entry in raw_pairs.replace("\n", ",").split(","):
        client_id, separator, secret = entry.strip().partition(":")
        if separator and client_id.strip() and secret.strip():
            configured.append((client_id.strip(), secret.strip()))
    return configured


def authenticate_backend_key(
    x_api_key: str | None,
    authorization: str | HTTPAuthorizationCredentials | None,
) -> ApiPrincipal:
    supplied = _presented_key(x_api_key, authorization)
    configured = _backend_keys()
    matched_client_id = ""
    for client_id, expected in configured:
        if supplied and hmac.compare_digest(supplied, expected):
            matched_client_id = client_id
    if not matched_client_id and supplied and dynamic_api_key_store.enabled:
        try:
            matched_client_id = dynamic_api_key_store.authenticate(supplied) or ""
        except ApiKeyStoreError as exc:
            raise HTTPException(
                status_code=503,
                detail="Kho API key tạm thời không khả dụng",
            ) from exc
    if not matched_client_id:
        if not configured and not dynamic_api_key_store.enabled:
            raise HTTPException(status_code=503, detail="Server chưa cấu hình backend API key")
        raise HTTPException(status_code=401, detail="API key không hợp lệ")
    return ApiPrincipal(client_id=matched_client_id)


def authenticate_partner_key(
    x_api_key: str | None,
    authorization: str | HTTPAuthorizationCredentials | None,
) -> ApiPrincipal:
    """Alias source-code compatibility; API mới dùng thuật ngữ backend integration."""
    return authenticate_backend_key(x_api_key, authorization)


def require_api_key(
    request: Request,
    x_api_key: str | None = Security(api_key_header),
    authorization: HTTPAuthorizationCredentials | None = Security(bearer_header),  # noqa: B008
) -> ApiPrincipal:
    principal = authenticate_backend_key(x_api_key, authorization)
    try:
        allowed, remaining, retry_after = backend_api_limiter.check(principal.client_id)
    except RateLimitUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Bộ giới hạn lưu lượng tạm thời không khả dụng",
        ) from exc
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Backend đã vượt quá giới hạn API",
            headers={"Retry-After": str(retry_after)},
        )
    request.state.api_client_id = principal.client_id
    request.state.api_rate_limit_remaining = remaining
    return principal


def require_admin_api_key(
    request: Request,
    x_api_key: str | None = Security(api_key_header),
    authorization: HTTPAuthorizationCredentials | None = Security(bearer_header),  # noqa: B008
) -> None:
    _require_key("ADMIN_API_KEY", x_api_key, authorization)
    request.state.api_client_id = "admin"
