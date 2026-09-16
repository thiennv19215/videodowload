import hmac
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from core.api_key_store import dynamic_api_key_store
from core.auth import require_api_key
from core.lightweight_api import (
    DownloadTooLargeError,
    ExtractError,
    InvalidTokenError,
    TokenUseLimitError,
    UpstreamStreamError,
    acquire_stream_slot,
    extract_batch,
    extract_channel,
    extract_runtime_snapshot,
    extract_video,
    iter_stream_proxy,
    open_stream_proxy,
    release_stream_slot,
    resolve_direct_redirect,
)
from core.models import (
    BatchDownloadRequest,
    ChannelRequest,
    ExtractRequest,
    ExtractResponse,
    PlatformExtractRequest,
    PublicChannelRequest,
)
from core.rate_limit import (
    RateLimitUnavailableError,
    backend_batch_limiter,
    public_api_limiter,
    public_batch_limiter,
    public_stream_limiter,
)
from core.security import detect_video_platform, resolve_client_ip
from core.telegram_bot import telegram_bot

WEB_DIR = Path(__file__).resolve().parent / "web"
WEB_OUT_DIR = WEB_DIR / "out"
safe_access_logger = logging.getLogger("gendownload.access")
safe_access_logger.setLevel(logging.INFO)
if not safe_access_logger.handlers:
    safe_access_handler = logging.StreamHandler()
    safe_access_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    safe_access_logger.addHandler(safe_access_handler)
safe_access_logger.propagate = False

@asynccontextmanager
async def lifespan(_: FastAPI):
    telegram_bot.start()
    try:
        yield
    finally:
        telegram_bot.stop()


app = FastAPI(
    title="Video Downloader API",
    description="API chuẩn hoá bóc tách và stream proxy video đa nền tảng, chạy một process không cần Redis.",
    version="2.0.0",
    lifespan=lifespan,
)

cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
if not cors_origins:
    cors_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8001",
        "http://127.0.0.1:8001",
    ]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Accept", "Authorization", "Content-Type", "Range", "X-API-Key"],
    expose_headers=["X-Request-ID", "X-RateLimit-Remaining", "Retry-After"],
)


def _request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", "")
    if not request_id:
        request_id = f"req_{secrets.token_urlsafe(12)}"
        request.state.request_id = request_id
    return request_id


def _status_error_code(status_code: int) -> str:
    return {
        400: "bad_request",
        401: "unauthorized",
        403: "forbidden",
        404: "not_found",
        408: "request_timeout",
        409: "conflict",
        413: "payload_too_large",
        416: "range_not_satisfiable",
        422: "validation_error",
        429: "rate_limited",
        500: "internal_error",
        502: "upstream_error",
        503: "service_unavailable",
        504: "upstream_timeout",
    }.get(status_code, "request_failed")


def _error_response(request: Request, status_code: int, detail: object) -> JSONResponse:
    if isinstance(detail, dict):
        payload = dict(detail)
        payload.pop("detail", None)
        payload.setdefault("code", _status_error_code(status_code))
        payload.setdefault("message", "Yêu cầu không thể được xử lý")
    else:
        payload = {
            "code": _status_error_code(status_code),
            "message": str(detail or "Yêu cầu không thể được xử lý"),
        }
    request_id = _request_id(request)
    payload.setdefault("request_id", request_id)
    return JSONResponse(
        status_code=status_code,
        content={"detail": payload},
        headers={"X-Request-ID": request_id},
    )


def _log_extract_error(request: Request, exc: ExtractError) -> None:
    safe_access_logger.warning(
        "extract failed request_id=%s code=%s error_type=%s detail=%s",
        _request_id(request),
        exc.code,
        type(exc).__name__,
        exc.detail,
        exc_info=exc,
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    response = _error_response(request, exc.status_code, exc.detail)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    fields = [
        {
            "field": ".".join(
                str(part) for part in error.get("loc", []) if part != "body"
            ) or "request",
            "message": error.get("msg", "Giá trị không hợp lệ"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return _error_response(
        request,
        422,
        {
            "code": "validation_error",
            "message": "Dữ liệu gửi lên chưa hợp lệ",
            "fields": fields,
        },
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(request: Request, exc: Exception):
    safe_access_logger.exception("Unhandled API error request_id=%s", _request_id(request), exc_info=exc)
    return _error_response(
        request,
        500,
        {
            "code": "internal_error",
            "message": "Máy chủ gặp lỗi ngoài dự kiến. Vui lòng thử lại sau",
        },
    )


@app.middleware("http")
async def safe_access_log(request: Request, call_next):
    started = time.monotonic()
    status_code = 500
    request_id = f"req_{secrets.token_urlsafe(12)}"
    request.state.request_id = request_id
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Request-ID"] = request_id
        return response
    finally:
        safe_access_logger.info(
            "%s path=%s status=%s client_id=%s request_id=%s duration_ms=%s",
            request.method,
            request.url.path,
            status_code,
            getattr(request.state, "api_client_id", "public"),
            request_id,
            int((time.monotonic() - started) * 1000),
        )


@app.middleware("http")
async def limit_public_extract_requests(request: Request, call_next):
    path = request.url.path
    is_stream_request = path in {"/api/stream", "/api/v1/stream", "/v1/stream"}
    is_public_api_request = path in {"/api/extract", "/api/channel", "/api/batch"}
    if is_stream_request or is_public_api_request:
        peer_host = request.client.host if request.client else "unknown"
        client_host = resolve_client_ip(
            peer_host,
            cf_connecting_ip=request.headers.get("CF-Connecting-IP", ""),
            x_forwarded_for=request.headers.get("X-Forwarded-For", ""),
        )
        limiter = public_stream_limiter if is_stream_request else public_api_limiter
        try:
            allowed, remaining, retry_after = limiter.check(client_host)
        except RateLimitUnavailableError as exc:
            return _error_response(
                request,
                503,
                {
                    "code": "rate_limit_unavailable",
                    "message": "Bộ giới hạn lưu lượng tạm thời không khả dụng",
                },
            )
        if not allowed:
            response = _error_response(
                request,
                429,
                {
                    "code": "rate_limited",
                    "message": "Bạn gửi quá nhiều yêu cầu, vui lòng thử lại sau",
                },
            )
            response.headers["Retry-After"] = str(retry_after)
            return response
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
    return await call_next(request)


if (WEB_OUT_DIR / "_next").is_dir():
    app.mount("/_next", StaticFiles(directory=WEB_OUT_DIR / "_next"), name="next_static")


def _public_base_url(request: Request) -> str:
    configured = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    request_base = str(request.base_url).rstrip("/")
    if not configured:
        return request_base

    # Keep local development links local even when the shared .env contains a
    # production PUBLIC_BASE_URL. Otherwise the browser receives tokens issued
    # by this local process but points them at the production hostname.
    request_host = (request.url.hostname or "").lower().rstrip(".")
    configured_host = (urlparse(configured).hostname or "").lower().rstrip(".")
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if request_host in local_hosts and configured_host not in local_hosts:
        return request_base
    return configured


@app.get("/", include_in_schema=False)
def homepage():
    index_file = WEB_OUT_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file, media_type="text/html")
    dev_frontend = os.getenv("FRONTEND_DEV_URL", "http://localhost:3000")
    return RedirectResponse(dev_frontend)


@app.get("/health", tags=["System"])
def health():
    runtime = extract_runtime_snapshot()
    memory_store_ok = bool(runtime.get("delivery_token_store", {}).get("ok"))
    payload = {
        "ok": memory_store_ok,
        "status": "healthy" if memory_store_ok else "degraded",
        "service": "video-downloader",
        "delivery_mode": "proxy_stream",
        "health_scope": "process_and_memory_store",
        "upstream_platforms_checked": False,
        "dynamic_api_keys": "sqlite" if dynamic_api_key_store.enabled else "disabled",
        "extract": runtime,
    }
    return JSONResponse(status_code=200 if memory_store_ok else 503, content=payload)


# ==============================================================================
# 1. CANONICAL & AUTO-DETECT DOWNLOAD ENDPOINTS
# ==============================================================================
@app.post(
    "/v1/download",
    response_model=ExtractResponse,
    tags=["Download"],
    summary="Lấy link tải video tự động nhận diện nền tảng",
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/v1/extract",
    response_model=ExtractResponse,
    tags=["Download"],
    summary="Alias bóc tách video tự động nhận diện nền tảng",
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/api/extract",
    response_model=ExtractResponse,
    tags=["Download"],
    summary="Endpoint public phục vụ frontend web",
)
@app.post(
    "/api/v1/download",
    response_model=ExtractResponse,
    include_in_schema=False,
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/api/v1/extract",
    response_model=ExtractResponse,
    include_in_schema=False,
    dependencies=[Depends(require_api_key)],
)
def extract_download_options(req: ExtractRequest, request: Request):
    try:
        return extract_video(req.url, _public_base_url(request))
    except ExtractError as exc:
        _log_extract_error(request, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        ) from exc


# ==============================================================================
# 2. STANDARDIZED PLATFORM-SPECIFIC ENDPOINTS
# ==============================================================================
PlatformType = Literal["tiktok", "facebook", "youtube", "douyin", "generic"]


@app.post(
    "/v1/{platform}/download",
    response_model=ExtractResponse,
    tags=["Platform Specific"],
    summary="Lấy link tải video theo nền tảng cụ thể (có validation URL)",
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/v1/{platform}/extract",
    response_model=ExtractResponse,
    tags=["Platform Specific"],
    summary="Alias bóc tách metadata theo nền tảng cụ thể",
    dependencies=[Depends(require_api_key)],
)
def extract_by_platform(
    platform: PlatformType,
    req: PlatformExtractRequest,
    request: Request,
):
    detected = detect_video_platform(req.url)
    if platform != "generic" and detected != platform:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "platform_mismatch",
                "message": f"URL không khớp với platform '{platform}' đã chỉ định",
                "requested_platform": platform,
                "detected_platform": detected,
            },
        )
    try:
        return extract_video(req.url, _public_base_url(request))
    except ExtractError as exc:
        _log_extract_error(request, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        ) from exc


# ==============================================================================
# 3. BATCH EXTRACT
# ==============================================================================
@app.post(
    "/v1/batch",
    tags=["Batch"],
    summary="Bóc tách danh sách nhiều video đồng thời",
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/v1/batch-download",
    tags=["Batch"],
    summary="Alias bóc tách danh sách nhiều video (v1 contract)",
    dependencies=[Depends(require_api_key)],
)
@app.post(
    "/api/batch",
    include_in_schema=False,
)
def extract_batch_videos(req: BatchDownloadRequest, request: Request):
    unique_url_count = len(dict.fromkeys(req.urls))
    if request.url.path == "/api/batch":
        peer_host = request.client.host if request.client else "unknown"
        rate_key = resolve_client_ip(
            peer_host,
            cf_connecting_ip=request.headers.get("CF-Connecting-IP", ""),
            x_forwarded_for=request.headers.get("X-Forwarded-For", ""),
        )
        limiter = public_batch_limiter
        detail = "Bạn đã vượt quá quota URL batch public"
    else:
        rate_key = getattr(request.state, "api_client_id", "unknown")
        limiter = backend_batch_limiter
        detail = "Backend đã vượt quá quota URL batch"
    try:
        allowed, _remaining, retry_after = limiter.check(
            rate_key,
            cost=unique_url_count,
        )
    except RateLimitUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail="Bộ giới hạn lưu lượng tạm thời không khả dụng",
        ) from exc
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=detail,
            headers={"Retry-After": str(retry_after)},
        )
    try:
        return extract_batch(
            req.urls,
            max_workers=req.max_workers,
            base_url=_public_base_url(request),
        )
    except ExtractError as exc:
        _log_extract_error(request, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        ) from exc


# ==============================================================================
# 4. STREAM & CHANNEL
# ==============================================================================
@app.get("/api/stream", deprecated=True)
@app.get("/api/v1/stream", tags=["Streaming"], summary="Stream hoặc tải video trực tiếp qua proxy")
@app.get("/v1/stream", tags=["Streaming"], summary="Alias stream tải video (v1 contract)")
def stream_resolved_format(
    t: str,
    range_header: str | None = Header(None, alias="Range"),
    direct: int = 0,
):
    delivery_mode = os.getenv("STREAM_DELIVERY_MODE", "proxy").lower().strip()
    allow_direct_redirects = os.getenv("ALLOW_DIRECT_CDN_REDIRECTS", "false").lower() in {
        "1",
        "true",
        "yes",
    }
    if allow_direct_redirects and (direct == 1 or delivery_mode in {"auto_redirect", "redirect"}):
        redirect_url = resolve_direct_redirect(t)
        if redirect_url:
            return RedirectResponse(url=redirect_url, status_code=307)

    if not acquire_stream_slot():
        raise HTTPException(status_code=503, detail="Dịch vụ stream đang bận, vui lòng thử lại")
    try:
        upstream, status_code, headers = open_stream_proxy(t, range_header)
    except TokenUseLimitError as exc:
        release_stream_slot()
        raise HTTPException(status_code=429, detail=str(exc), headers={"Retry-After": "60"}) from exc
    except InvalidTokenError as exc:
        release_stream_slot()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DownloadTooLargeError as exc:
        release_stream_slot()
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except UpstreamStreamError as exc:
        release_stream_slot()
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ValueError as exc:
        release_stream_slot()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        release_stream_slot()
        raise
    return StreamingResponse(
        iter_stream_proxy(upstream, on_close=release_stream_slot),
        status_code=status_code,
        headers=headers,
    )


@app.post("/api/channel", tags=["Channel"], summary="Lấy danh sách video từ Profile/Channel")
def list_public_channel_items(req: PublicChannelRequest, request: Request):
    try:
        return extract_channel(req.url, req.limit)
    except ExtractError as exc:
        _log_extract_error(request, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        ) from exc


@app.post(
    "/v1/channel",
    tags=["Channel"],
    summary="Alias lấy danh sách video từ Profile/Channel",
    dependencies=[Depends(require_api_key)],
)
def list_channel_items(req: ChannelRequest, request: Request):
    try:
        return extract_channel(req.url, req.limit)
    except ExtractError as exc:
        _log_extract_error(request, exc)
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.code,
                "message": exc.message,
            },
        ) from exc


@app.post("/v1/telegram/webhook", tags=["Telegram"], summary="Webhook nhận update từ Telegram Bot")
async def telegram_webhook(
    request: Request,
    telegram_secret: str | None = Header(None, alias="X-Telegram-Bot-Api-Secret-Token"),
):
    if not telegram_bot.is_enabled:
        raise HTTPException(status_code=400, detail="Telegram Bot chưa được cấu hình token")
    if telegram_bot.mode != "webhook":
        raise HTTPException(status_code=409, detail="Telegram Bot đang chạy chế độ polling")
    expected_secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not expected_secret:
        raise HTTPException(status_code=503, detail="Server chưa cấu hình TELEGRAM_WEBHOOK_SECRET")
    if not telegram_secret or not hmac.compare_digest(telegram_secret, expected_secret):
        raise HTTPException(status_code=401, detail="Telegram webhook secret không hợp lệ")
    data = await request.json()
    message = data.get("message")
    callback_query = data.get("callback_query")
    if message and not telegram_bot.submit_message(message):
        raise HTTPException(status_code=429, detail="Telegram Bot đang xử lý quá nhiều yêu cầu")
    if callback_query:
        telegram_bot.handle_callback_query(callback_query)
    return {"ok": True}


@app.get("/{file_path:path}", include_in_schema=False)
def frontend_assets(file_path: str):
    target = WEB_OUT_DIR / file_path
    if target.is_file():
        return FileResponse(target)
    index_file = WEB_OUT_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file, media_type="text/html")
    raise HTTPException(status_code=404, detail="Not Found")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8001")),
        access_log=False,
    )
