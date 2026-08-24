from pydantic import BaseModel, ConfigDict, Field, field_validator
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
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="Đường link video (TikTok, Douyin, Facebook Reels/Watch, YouTube, v.v.)")

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class ChannelVideosRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username_or_url: str = Field(..., description="Username kênh (ví dụ: @username) hoặc link profile kênh")
    limit: int = Field(10, ge=1, le=50, description="Số lượng video mới nhất cần lấy")


class BatchDownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urls: List[str] = Field(..., min_length=1, max_length=50, description="Danh sách các link video cần tải")
    max_workers: int = Field(3, ge=1, le=10, description="Số luồng tải song song")

    @field_validator("urls")
    @classmethod
    def validate_urls(cls, values: List[str]) -> List[str]:
        from core.security import validate_public_http_url

        return [validate_public_http_url(value, resolve_dns=False) for value in values]


class DownloadJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="URL video công khai cần tải")
    idempotency_key: Optional[str] = Field(
        None,
        min_length=1,
        max_length=128,
        description="Khóa chống tạo job trùng từ client",
    )

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="URL video/post cần bóc metadata và format")

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class ChannelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="URL channel, playlist hoặc profile")
    limit: int = Field(30, ge=1, le=1000, description="Số video tối đa cần liệt kê")

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class ZipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urls: List[str] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Danh sách URL video cần đóng gói",
    )
    quality: str = Field(
        "best",
        description="best, audio hoặc chiều cao tối đa như 720",
    )

    @field_validator("urls")
    @classmethod
    def validate_urls(cls, values: List[str]) -> List[str]:
        from core.security import validate_public_http_url

        return [validate_public_http_url(value, resolve_dns=False) for value in values]

    @field_validator("quality")
    @classmethod
    def validate_quality(cls, value: str) -> str:
        clean = str(value or "best").strip().lower()
        if clean in {"best", "audio"}:
            return clean
        if clean.isdigit() and 1 <= int(clean) <= 4320:
            return clean
        raise ValueError("quality phải là best, audio hoặc chiều cao từ 1 đến 4320")


class UserMetadata(BaseModel):
    id: str = ""
    username: str = ""
    display_name: str = ""
    avatar_url: Optional[str] = None
    profile_url: Optional[str] = None
    bio: str = ""
    verified: Optional[bool] = None
    followers: Optional[int] = None
    following: Optional[int] = None
    total_likes: Optional[int] = None


class EngagementMetadata(BaseModel):
    views: Optional[int] = None
    likes: Optional[int] = None
    comments: Optional[int] = None
    shares: Optional[int] = None
    favorites: Optional[int] = None
    downloads: Optional[int] = None


class MediaFormatResponse(BaseModel):
    label: str
    type: str
    ext: str
    filesize: Optional[int] = None
    download_url: str
    stream_url: str
    format_id: str = ""
    height: Optional[int] = None
    has_video: bool
    has_audio: bool


class ExtractResponse(BaseModel):
    video_id: str = ""
    webpage_url: str
    title: str = ""
    caption: str = ""
    description: str = ""
    content: str = ""
    hashtags: List[str] = Field(default_factory=list)
    mentions: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    user: UserMetadata
    thumbnail: Optional[str] = None
    duration: Optional[int] = None
    published_at: Optional[str] = None
    source: str
    provider: str
    author: str = ""
    views: Optional[int] = None
    engagement: EngagementMetadata
    download_url: str
    stream_url: str
    formats: List[MediaFormatResponse] = Field(default_factory=list)


class DownloadResponse(ExtractResponse):
    success: bool = True


class BatchExtractItem(DownloadResponse):
    source_url: str


class BatchFailure(BaseModel):
    url: str
    error: str


class BatchDownloadResponse(BaseModel):
    success: bool
    total_requested: int
    total_downloaded: int
    total_failed: int
    downloaded: List[BatchExtractItem] = Field(default_factory=list)
    failed: List[BatchFailure] = Field(default_factory=list)


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    platform: str = "generic"
    stage: str
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    status_url: Optional[str] = None
    result: Optional[DownloadResponse] = None
    error: Optional[str] = None
