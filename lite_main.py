import os
import logging
import secrets
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from core.lightweight_api import (
    ExtractError,
    InvalidTokenError,
    TokenUseLimitError,
    DownloadTooLargeError,
    UpstreamStreamError,
    extract_channel,
    extract_runtime_snapshot,
    extract_video,
    iter_stream_proxy,
    open_stream_proxy,
    acquire_stream_slot,
    release_stream_slot,
)
from core.models import ChannelRequest, ExtractRequest, ExtractResponse
from core.rate_limit import RateLimitUnavailableError, public_api_limiter, public_stream_limiter


STATIC_DIR = Path(__file__).resolve().parent / "static"
safe_access_logger = logging.getLogger("gendownload.access")
safe_access_logger.setLevel(logging.INFO)
if not safe_access_logger.handlers:
    safe_access_handler = logging.StreamHandler()
    safe_access_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    safe_access_logger.addHandler(safe_access_handler)
safe_access_logger.propagate = False

app = FastAPI(
    title="Video Downloader Lite API",
    description="API provider-based trả link stream backend, không worker hoặc FFmpeg.",
    version="1.6.1",
)

cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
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
            "%s path=%s status=%s client_id=public request_id=%s duration_ms=%s",
            request.method,
            request.url.path,
            status_code,
            request_id,
            int((time.monotonic() - started) * 1000),
        )


@app.middleware("http")
async def limit_public_extract_requests(request: Request, call_next):
    limited_paths = {"/api/extract", "/api/channel", "/api/stream", "/api/v1/stream"}
    if request.url.path in limited_paths:
        client_host = request.client.host if request.client else "unknown"
        limiter = (
            public_stream_limiter
            if request.url.path in {"/api/stream", "/api/v1/stream"}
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


def _public_base_url(request: Request) -> str:
    configured = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    return configured or str(request.base_url).rstrip("/")


@app.get("/", include_in_schema=False)
def homepage():
    return FileResponse(STATIC_DIR / "index.html", media_type="text/html")


@app.get("/health")
def health():
    return {
        "ok": True,
        "status": "healthy",
        "service": "video-downloader-lite",
        "delivery_mode": "proxy_stream",
        "extract": extract_runtime_snapshot(),
    }


@app.post("/api/extract", response_model=ExtractResponse)
def extract_download_options(req: ExtractRequest, request: Request):
    try:
        return extract_video(req.url, _public_base_url(request))
    except ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/stream", deprecated=True)
@app.get("/api/v1/stream")
def stream_resolved_format(
    t: str,
    range_header: str | None = Header(None, alias="Range"),
):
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


@app.post("/api/channel")
def list_channel_items(req: ChannelRequest):
    try:
        return extract_channel(req.url, req.limit)
    except ExtractError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "lite_main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8001")),
        access_log=False,
    )
