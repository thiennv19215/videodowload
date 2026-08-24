import os
import logging
import secrets
import time
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

load_dotenv()

from core.models import (
    DownloadRequest,
    ChannelVideosRequest,
    BatchDownloadRequest,
    DownloadJobRequest,
    ExtractRequest,
    PlatformExtractRequest,
    ChannelRequest,
    ExtractResponse,
    DownloadResponse,
    BatchDownloadResponse,
    JobStatusResponse,
)
from core.registry import default_downloader
from core.security import detect_video_platform
from core.auth import ApiPrincipal, require_admin_api_key, require_api_key
from core.jobs import (
    QUEUE_NAMES,
    QueueCapacityError,
    QueueStateError,
    QueueUnavailableError,
    cancel_download_job,
    enqueue_download_job,
    get_download_job,
    get_redis_connection,
    serialize_job,
)
from core.ip_rotator import get_current_public_ip, rotate_vps_elastic_ip
from core.lightweight_api import (
    ExtractError,
    InvalidTokenError,
    TokenUseLimitError,
    DownloadTooLargeError,
    UpstreamStreamError,
    extract_batch,
    extract_channel,
    extract_runtime_snapshot,
    extract_video,
    iter_stream_proxy,
    open_stream_proxy,
    acquire_stream_slot,
    release_stream_slot,
)
from core.rate_limit import (
    RateLimitUnavailableError,
    partner_batch_limiter,
    public_api_limiter,
    public_stream_limiter,
)

DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "./downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
STATIC_DIR = Path(__file__).resolve().parent / "static"
safe_access_logger = logging.getLogger("gendownload.access")
safe_access_logger.setLevel(logging.INFO)
if not safe_access_logger.handlers:
    safe_access_handler = logging.StreamHandler()
    safe_access_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    safe_access_logger.addHandler(safe_access_handler)
safe_access_logger.propagate = False

app = FastAPI(
    title="Centralized Video Downloader API",
    description="Dịch vụ extract video đa nền tảng, trả link stream của backend và không lưu media.",
    version="1.7.0",
)

configured_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-RateLimit-Remaining", "Retry-After"],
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
    limited_paths = {
        "/api/extract",
        "/api/channel",
        "/api/stream",
        "/api/v1/stream",
        "/api/partner/v1/stream",
    }
    if request.url.path in limited_paths:
        client_host = request.client.host if request.client else "unknown"
        limiter = (
            public_stream_limiter
            if request.url.path
            in {"/api/stream", "/api/v1/stream", "/api/partner/v1/stream"}
            else public_api_limiter
        )
        try:
            allowed, remaining, retry_after = limiter.check(client_host)
        except RateLimitUnavailableError as exc:
            return JSONResponse(status_code=503, content={"detail": str(exc)})
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Bạn gửi quá nhiều yêu cầu, vui lòng thử lại sau"},
                headers={"Retry-After": str(retry_after)},
            )
        response = await call_next(request)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
    return await call_next(request)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def downloader_homepage():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


def _public_base_url(request: Request | None) -> str:
    configured = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if configured:
        return configured
    return str(request.base_url).rstrip("/") if request is not None else ""


def _queue_snapshot() -> dict:
    if not os.getenv("REDIS_URL", "").strip():
        return {"running": 0, "waiting": 0}
    try:
        from rq import Queue
        from rq.registry import StartedJobRegistry

        connection = get_redis_connection()
        connection.ping()
        return {
            "running": sum(
                StartedJobRegistry(name, connection=connection).count
                for name in QUEUE_NAMES
            ),
            "waiting": sum(Queue(name, connection=connection).count for name in QUEUE_NAMES),
        }
    except Exception:
        return {"running": 0, "waiting": 0, "available": False}


@app.get("/files/{file_path:path}", include_in_schema=False)
def download_local_file(file_path: str, _: ApiPrincipal = Depends(require_api_key)):
    root = Path(DOWNLOAD_DIR).resolve()
    target = (root / file_path).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy file") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file")
    return FileResponse(target, media_type="video/mp4", filename=target.name)


@app.get("/health")
def health_check(response: Response):
    queue = _queue_snapshot()
    redis_required = any(
        os.getenv(name, "false").lower() in {"true", "1", "yes"}
        for name in ("TOKEN_STORE_REDIS_REQUIRED", "RATE_LIMIT_REDIS_REQUIRED")
    )
    redis_available = queue.get("available", True)
    healthy = not redis_required or redis_available
    if not healthy:
        response.status_code = 503
    return {
        "ok": healthy,
        "queue": queue,
        "extract": extract_runtime_snapshot(),
        "status": "healthy" if healthy else "degraded",
        "service": "video-downloader",
        "delivery_mode": "proxy_stream",
        "async_queue_configured": bool(os.getenv("REDIS_URL", "").strip()),
        "supported_platforms": [
            "tiktok",
            "douyin",
            "facebook",
            "youtube",
            "generic_ytdlp",
        ],
    }


@app.post("/api/extract", response_model=ExtractResponse)
def extract_download_options(req: ExtractRequest, request: Request):
    """Bóc metadata và trả link stream của backend; không lộ URL provider."""
    try:
        return extract_video(req.url, _public_base_url(request))
    except ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/stream", tags=["Frontend API"])
@app.get("/api/v1/stream", deprecated=True, tags=["Compatibility"])
@app.get("/api/partner/v1/stream", tags=["Partner API"])
def stream_resolved_format(
    t: str,
    range_header: str | None = Header(None, alias="Range"),
):
    """Proxy video theo luồng từ provider, hỗ trợ Range và không lưu file."""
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


def _validate_requested_platform(url: str, requested_platform: str) -> str:
    detected = detect_video_platform(url)
    if requested_platform != detected:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "platform_mismatch",
                "requested_platform": requested_platform,
                "detected_platform": detected,
                "message": "Platform khai báo không khớp với hostname của URL",
            },
        )
    return detected


def _extract_partner_video(url: str, platform: str, request: Request) -> dict:
    _validate_requested_platform(url, platform)
    try:
        return {
            "success": True,
            "request_id": getattr(
                request.state,
                "request_id",
                f"req_{secrets.token_urlsafe(12)}",
            ),
            "expires_in": max(
                60,
                int(os.getenv("LIGHTWEIGHT_TOKEN_TTL_SECONDS", "900")),
            ),
            **extract_video(
                url,
                _public_base_url(request),
                stream_path="/api/partner/v1/stream",
            ),
        }
    except ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    "/api/v1/extract",
    deprecated=True,
    response_model=DownloadResponse,
    tags=["Compatibility"],
    summary="Alias cũ của Partner Extract API",
)
@app.post(
    "/api/partner/v1/extract",
    response_model=DownloadResponse,
    tags=["Partner API"],
    summary="Backend đối tác extract video",
)
def extract_partner_video(
    req: PlatformExtractRequest,
    request: Request,
    _: ApiPrincipal = Depends(require_api_key),
):
    platform = req.platform or detect_video_platform(req.url)
    return _extract_partner_video(req.url, platform, request)


@app.post(
    "/api/v1/{platform}/download",
    deprecated=True,
    response_model=DownloadResponse,
    tags=["Compatibility"],
    summary="Alias cũ tải theo nền tảng",
)
@app.post(
    "/api/partner/v1/{platform}/download",
    response_model=DownloadResponse,
    tags=["Partner API"],
    summary="Lấy link tải theo nền tảng",
)
def download_video_by_platform(
    platform: Literal["tiktok", "facebook", "youtube", "douyin", "generic"],
    req: ExtractRequest,
    request: Request,
    _: ApiPrincipal = Depends(require_api_key),
):
    return _extract_partner_video(req.url, platform, request)


@app.post("/api/channel")
def list_channel_items(req: ChannelRequest):
    """Liệt kê channel/playlist/profile bằng flat extraction, không tải video."""
    try:
        return extract_channel(req.url, req.limit)
    except ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/v1/ip-status")
def ip_status(_: None = Depends(require_admin_api_key)):
    """Kiểm tra IP hiện tại của VPS và cấu hình xoay IP."""
    ip_info = get_current_public_ip()
    return {
        "success": True,
        "public_ip": ip_info.get("ip"),
        "aws_instance_id": os.getenv("AWS_INSTANCE_ID", ""),
        "aws_region": os.getenv("AWS_REGION", "ap-southeast-1"),
        "has_proxy_rotation_url": bool(os.getenv("PROXY_ROTATION_URL")),
    }


@app.post("/api/v1/rotate-ip")
def trigger_rotate_ip(
    force: bool = False,
    _: None = Depends(require_admin_api_key),
):
    """Kích hoạt xoay Elastic IP VPS hoặc xoay Proxy theo yêu cầu."""
    result = rotate_vps_elastic_ip(force=force)
    return result


@app.post(
    "/api/v1/download",
    response_model=DownloadResponse,
    deprecated=True,
    tags=["Compatibility"],
)
def download_single_video(
    req: DownloadRequest,
    request: Request,
    _: ApiPrincipal = Depends(require_api_key),
):
    """
    Endpoint tích hợp: bóc metadata và trả link stream của backend.
    Không tải trước, lưu file hoặc ghép FFmpeg.
    """
    platform = req.platform or detect_video_platform(req.url)
    return _extract_partner_video(req.url, platform, request)


@app.post(
    "/api/v1/jobs",
    deprecated=True,
    status_code=202,
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Compatibility"],
)
@app.post(
    "/api/partner/v1/jobs",
    status_code=202,
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Partner API"],
)
def create_download_job(
    req: DownloadJobRequest,
    _: ApiPrincipal = Depends(require_api_key),
):
    try:
        job = enqueue_download_job(
            url=req.url,
            idempotency_key=req.idempotency_key,
            public_base_url=os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/"),
        )
        response = serialize_job(job)
        response["status_url"] = f"/api/partner/v1/jobs/{job.id}"
        return response
    except QueueCapacityError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except QueueUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get(
    "/api/v1/jobs/{job_id}",
    deprecated=True,
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Compatibility"],
)
@app.get(
    "/api/partner/v1/jobs/{job_id}",
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Partner API"],
)
def get_download_job_status(
    job_id: str,
    _: ApiPrincipal = Depends(require_api_key),
):
    try:
        job = get_download_job(job_id)
    except QueueUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy download job")
    return serialize_job(job)


@app.delete(
    "/api/v1/jobs/{job_id}",
    deprecated=True,
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Compatibility"],
)
@app.delete(
    "/api/partner/v1/jobs/{job_id}",
    response_model=JobStatusResponse,
    response_model_exclude_none=True,
    tags=["Partner API"],
)
def cancel_download_job_endpoint(
    job_id: str,
    _: ApiPrincipal = Depends(require_api_key),
):
    try:
        job = cancel_download_job(job_id)
    except QueueStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except QueueUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy download job")
    return serialize_job(job)


@app.post("/api/v1/channel/videos", deprecated=True, tags=["Compatibility"])
@app.post("/api/partner/v1/channel/videos", tags=["Partner API"])
def get_channel_latest_videos(
    req: ChannelVideosRequest,
    _: ApiPrincipal = Depends(require_api_key),
):
    """
    Cào danh sách các video mới nhất từ trang profile kênh (TikTok, v.v.).
    """
    if str(req.username_or_url).strip().startswith(("http://", "https://")):
        try:
            result = extract_channel(req.username_or_url, req.limit)
        except ExtractError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "success": True,
            "username_or_url": req.username_or_url,
            "count": result["count"],
            "video_urls": [item["url"] for item in result["items"]],
            "items": result["items"],
            "source": result["source"],
        }

    video_urls = default_downloader.get_channel_videos(req.username_or_url, limit=req.limit)
    return {
        "success": True,
        "username_or_url": req.username_or_url,
        "count": len(video_urls),
        "video_urls": video_urls,
    }


@app.post(
    "/api/v1/batch-download",
    response_model=BatchDownloadResponse,
    deprecated=True,
    tags=["Compatibility"],
)
@app.post(
    "/api/partner/v1/batch-download",
    response_model=BatchDownloadResponse,
    tags=["Partner API"],
)
def download_batch_videos(
    req: BatchDownloadRequest,
    request: Request,
    principal: ApiPrincipal = Depends(require_api_key),
):
    """
    Bóc link stream backend hàng loạt và không lưu file.
    """
    try:
        allowed, _, retry_after = partner_batch_limiter.check(principal.client_id)
    except RateLimitUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Đối tác đã vượt giới hạn batch API",
            headers={"Retry-After": str(retry_after)},
        )
    return extract_batch(
        urls=req.urls,
        max_workers=req.max_workers,
        base_url=_public_base_url(request),
        stream_path="/api/partner/v1/stream",
    )


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8001))
    print(f"[*] Khởi động Centralized Video Downloader API tại: http://localhost:{port}")
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True, access_log=False)
