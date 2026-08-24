import os
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from core.models import (
    DownloadRequest,
    ChannelVideosRequest,
    BatchDownloadRequest,
)
from core.registry import default_downloader
from core.ip_rotator import get_current_public_ip, rotate_vps_elastic_ip

DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "./downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

app = FastAPI(
    title="Centralized Video Downloader API",
    description="Dịch vụ tải video đa nền tảng (TikTok, Douyin, Facebook, YouTube...) không logo, hỗ trợ đa luồng và xoay IP tự động.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount thư mục lưu file để các dự án khác có thể tải video qua HTTP URL
app.mount("/files", StaticFiles(directory=DOWNLOAD_DIR), name="files")


@app.get("/health")
def health_check():
    ip_info = get_current_public_ip()
    return {
        "status": "healthy",
        "service": "video-downloader",
        "current_ip": ip_info.get("ip"),
        "supported_platforms": ["tiktok", "douyin", "facebook", "generic_ytdlp"],
    }


@app.get("/api/v1/ip-status")
def ip_status():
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
def trigger_rotate_ip(force: bool = False):
    """Kích hoạt xoay Elastic IP VPS hoặc xoay Proxy theo yêu cầu."""
    result = rotate_vps_elastic_ip(force=force)
    return result



@app.post("/api/v1/download")
def download_single_video(req: DownloadRequest):
    """
    Tải 1 video đơn lẻ từ URL bất kỳ (TikTok, FB, Douyin, YouTube...).
    Tự động bóc tách không watermark.
    """
    res = default_downloader.download(
        url=req.url,
        dest_dir=req.dest_dir or DOWNLOAD_DIR,
        custom_filename=req.custom_filename,
        prefer_single_file=req.prefer_single_file,
    )
    if not res.success:
        raise HTTPException(status_code=400, detail=res.error or "Tải video thất bại")
    
    result_dict = res.to_dict()
    if res.file_path:
        filename = os.path.basename(res.file_path)
        result_dict["download_url"] = f"/files/{filename}"

    return result_dict


@app.post("/api/v1/channel/videos")
def get_channel_latest_videos(req: ChannelVideosRequest):
    """
    Cào danh sách các video mới nhất từ trang profile kênh (TikTok, v.v.).
    """
    video_urls = default_downloader.get_channel_videos(
        username_or_url=req.username_or_url,
        limit=req.limit,
    )
    return {
        "success": True,
        "username_or_url": req.username_or_url,
        "count": len(video_urls),
        "video_urls": video_urls,
    }


@app.post("/api/v1/batch-download")
def download_batch_videos(req: BatchDownloadRequest):
    """
    Tải hàng loạt video cùng lúc với chế độ đa luồng song song.
    """
    res = default_downloader.download_batch(
        urls=req.urls,
        dest_dir=req.dest_dir or DOWNLOAD_DIR,
        max_workers=req.max_workers,
    )
    return res


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8001))
    print(f"[*] Khởi động Centralized Video Downloader API tại: http://localhost:{port}")
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
