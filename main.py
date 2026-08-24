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
from core.storage import default_storage

DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "./downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

app = FastAPI(
    title="Centralized Video Downloader API",
    description="Dịch vụ tải video đa nền tảng (TikTok, Douyin, Facebook, YouTube...) không logo, hỗ trợ đa luồng, xoay IP tự động và lưu trữ Cloudflare R2.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount thư mục lưu file để các dự án khác có thể tải video qua HTTP URL (khi lưu local)
app.mount("/files", StaticFiles(directory=DOWNLOAD_DIR), name="files")


@app.get("/health")
def health_check():
    ip_info = get_current_public_ip()
    return {
        "status": "healthy",
        "service": "video-downloader",
        "current_ip": ip_info.get("ip"),
        "r2_storage_configured": default_storage.is_configured(),
        "r2_storage_enabled": default_storage.is_enabled(),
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


@app.get("/api/v1/storage/status")
def storage_status():
    """Kiểm tra cấu hình lưu trữ Cloudflare R2."""
    return {
        "configured": default_storage.is_configured(),
        "enabled": default_storage.is_enabled(),
        "bucket_name": default_storage.bucket_name if default_storage.is_configured() else "",
        "public_domain": default_storage.public_domain,
        "auto_delete_local": default_storage.auto_delete_local,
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
    Tự động bóc tách không watermark và hỗ trợ tự động tải lên Cloudflare R2.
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
    
    # Xác định có upload lên Cloudflare R2 không
    should_upload_r2 = (
        req.upload_to_r2 if req.upload_to_r2 is not None else default_storage.is_enabled()
    )

    if res.file_path and os.path.exists(res.file_path):
        filename = os.path.basename(res.file_path)
        local_url = f"/files/{filename}"
        result_dict["local_download_url"] = local_url
        result_dict["download_url"] = local_url

        if should_upload_r2:
            upload_res = default_storage.upload_file(
                local_file_path=res.file_path,
                auto_delete=req.delete_local_after_upload,
            )
            result_dict["r2"] = upload_res
            if upload_res.get("success"):
                result_dict["download_url"] = upload_res["r2_url"]
                result_dict["r2_url"] = upload_res["r2_url"]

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
    Tự động hỗ trợ upload lên Cloudflare R2.
    """
    res = default_downloader.download_batch(
        urls=req.urls,
        dest_dir=req.dest_dir or DOWNLOAD_DIR,
        max_workers=req.max_workers,
    )

    should_upload_r2 = (
        req.upload_to_r2 if req.upload_to_r2 is not None else default_storage.is_enabled()
    )

    if should_upload_r2 and "results" in res:
        for item in res["results"]:
            if item.get("success") and item.get("file_path") and os.path.exists(item["file_path"]):
                filename = os.path.basename(item["file_path"])
                item["local_download_url"] = f"/files/{filename}"
                upload_res = default_storage.upload_file(
                    local_file_path=item["file_path"],
                    auto_delete=req.delete_local_after_upload,
                )
                item["r2"] = upload_res
                if upload_res.get("success"):
                    item["download_url"] = upload_res["r2_url"]
                    item["r2_url"] = upload_res["r2_url"]
            elif item.get("success") and item.get("file_path"):
                filename = os.path.basename(item["file_path"])
                item["download_url"] = f"/files/{filename}"

    return res


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8001))
    print(f"[*] Khởi động Centralized Video Downloader API tại: http://localhost:{port}")
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)

