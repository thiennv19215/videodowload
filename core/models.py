from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from dataclasses import dataclass, field


@dataclass
class DownloadResult:
    """Kết quả trả về thống nhất của mọi nền tảng tải video"""
    success: bool
    platform: str
    video_id: str
    file_path: str = ""
    title: str = ""
    author: str = ""
    author_username: str = ""
    engine: str = ""
    error: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "platform": self.platform,
            "video_id": self.video_id,
            "file_path": self.file_path,
            "title": self.title,
            "author": self.author,
            "author_username": self.author_username,
            "engine": self.engine,
            "error": self.error,
            "metadata": self.metadata,
        }


# Request Models cho API
class DownloadRequest(BaseModel):
    url: str = Field(..., description="Đường link video (TikTok, Douyin, Facebook Reels/Watch, YouTube, v.v.)")
    dest_dir: Optional[str] = Field(None, description="Thư mục lưu video tùy chọn")
    custom_filename: Optional[str] = Field(None, description="Tên file tùy chỉnh")
    prefer_single_file: bool = Field(False, description="Ưu tiên tải video trực tiếp 1 file")
    upload_to_r2: Optional[bool] = Field(None, description="Tự động upload lên Cloudflare R2 sau khi tải (nếu None sẽ theo cấu hình ENABLE_R2_STORAGE)")
    delete_local_after_upload: Optional[bool] = Field(None, description="Xóa file trên server sau khi upload R2 thành công")


class ChannelVideosRequest(BaseModel):
    username_or_url: str = Field(..., description="Username kênh (ví dụ: @username) hoặc link profile kênh")
    limit: int = Field(10, ge=1, le=50, description="Số lượng video mới nhất cần lấy")


class BatchDownloadRequest(BaseModel):
    urls: List[str] = Field(..., description="Danh sách các link video cần tải")
    dest_dir: Optional[str] = Field(None, description="Thư mục lưu video")
    max_workers: int = Field(3, ge=1, le=10, description="Số luồng tải song song")
    upload_to_r2: Optional[bool] = Field(None, description="Tự động upload tất cả lên Cloudflare R2 sau khi tải")
    delete_local_after_upload: Optional[bool] = Field(None, description="Xóa file local sau khi upload R2")

