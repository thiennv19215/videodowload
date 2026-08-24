import hmac
import os
from typing import Optional, Union

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer


api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ApiKeyAuth",
    auto_error=False,
)
bearer_header = HTTPBearer(
    scheme_name="BearerAuth",
    auto_error=False,
)


def _presented_key(
    x_api_key: Optional[str],
    authorization: Optional[Union[str, HTTPAuthorizationCredentials]],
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
    x_api_key: Optional[str],
    authorization: Optional[Union[str, HTTPAuthorizationCredentials]],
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


def require_api_key(
    x_api_key: Optional[str] = Security(api_key_header),
    authorization: Optional[HTTPAuthorizationCredentials] = Security(bearer_header),
) -> None:
    _require_key("API_KEY", x_api_key, authorization)


def require_admin_api_key(
    x_api_key: Optional[str] = Security(api_key_header),
    authorization: Optional[HTTPAuthorizationCredentials] = Security(bearer_header),
) -> None:
    _require_key("ADMIN_API_KEY", x_api_key, authorization)
