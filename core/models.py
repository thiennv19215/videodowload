from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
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
    platform: Literal["tiktok", "facebook", "youtube", "douyin", "generic"] | None = Field(
        None,
        description="Nền tảng dự kiến; bỏ trống chỉ để tương thích client cũ",
    )

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class PlatformExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: Literal["tiktok", "facebook", "youtube", "douyin", "generic"] | None = Field(
        None,
        description="Hint nền tảng tùy chọn; backend tự nhận diện nếu bỏ trống",
    )
    url: str = Field(..., description="URL video công khai cần bóc metadata và format")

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

    urls: list[str] = Field(..., min_length=1, max_length=50, description="Danh sách các link video cần tải")
    max_workers: int = Field(3, ge=1, le=10, description="Số luồng tải song song")

    @field_validator("urls")
    @classmethod
    def validate_urls(cls, values: list[str]) -> list[str]:
        from core.security import validate_public_http_url

        return [validate_public_http_url(value, resolve_dns=False) for value in values]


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


class PublicChannelRequest(BaseModel):
    """Public channel contract with a deliberately smaller per-request limit."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(..., description="URL channel, playlist hoặc profile")
    limit: int = Field(30, ge=1, le=30, description="Số video tối đa cần liệt kê")

    @field_validator("url")
    @classmethod
    def validate_url_shape(cls, value: str) -> str:
        from core.security import validate_public_http_url

        return validate_public_http_url(value, resolve_dns=False)


class ApiKeyCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(
        ...,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$",
        description="Định danh backend được cấp key",
    )
    description: str = Field("", max_length=200)
    expires_in_days: int | None = Field(
        None,
        ge=1,
        le=3650,
        description="Số ngày hiệu lực; bỏ trống nếu không tự hết hạn",
    )


class UserMetadata(BaseModel):
    id: str = ""
    username: str = ""
    display_name: str = ""
    avatar_url: str | None = None
    profile_url: str | None = None
    bio: str = ""
    verified: bool | None = None
    followers: int | None = None
    following: int | None = None
    total_likes: int | None = None


class EngagementMetadata(BaseModel):
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    favorites: int | None = None
    downloads: int | None = None


class MediaFormatResponse(BaseModel):
    label: str
    type: str
    ext: str
    filesize: int | None = None
    download_url: str
    stream_url: str
    format_id: str = ""
    height: int | None = None
    has_video: bool
    has_audio: bool


class ExtractResponse(BaseModel):
    video_id: str = ""
    webpage_url: str
    title: str = ""
    caption: str = ""
    description: str = ""
    content: str = ""
    hashtags: list[str] = Field(default_factory=list)
    mentions: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    user: UserMetadata
    thumbnail: str | None = None
    duration: int | None = None
    published_at: str | None = None
    source: str
    platform: Literal["tiktok", "facebook", "youtube", "douyin", "rednote", "generic"]
    provider: str
    author: str = ""
    views: int | None = None
    engagement: EngagementMetadata
    download_url: str
    stream_url: str
    formats: list[MediaFormatResponse] = Field(default_factory=list)


class DownloadResponse(ExtractResponse):
    success: bool = True
    request_id: str = ""
    expires_in: int = Field(default=900, ge=60)


class BatchExtractItem(DownloadResponse):
    source_url: str


class BatchFailure(BaseModel):
    url: str
    code: str = "extract_failed"
    error: str


class BatchDownloadResponse(BaseModel):
    success: bool
    total_requested: int
    total_downloaded: int
    total_failed: int
    downloaded: list[BatchExtractItem] = Field(default_factory=list)
    failed: list[BatchFailure] = Field(default_factory=list)
