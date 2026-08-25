from abc import ABC, abstractmethod


class ProviderError(RuntimeError):
    """Lỗi khi một provider không thể bóc tách link tải từ URL."""


# Alias tương thích cũ
LinkProviderError = ProviderError


class BaseProvider(ABC):
    """Interface cơ bản cho mọi bộ bóc tách nền tảng (TikTok, Douyin, YouTube, Facebook...)."""

    name: str = "base"
    platform: str = "generic"
    parallel_group: str | None = None

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """Kiểm tra xem provider này có hỗ trợ URL đầu vào không."""
        pass

    @abstractmethod
    def extract(self, url: str) -> dict:
        """Bóc tách metadata và link video sạch không tải file về đĩa."""
        pass

    def can_handle_channel(self, url: str) -> bool:
        """Kiểm tra xem provider có hỗ trợ quét kênh/profile URL này không."""
        return False

    def extract_channel(self, url: str, limit: int = 30) -> dict | None:
        """Quét danh sách video trong kênh/profile."""
        return None


# Alias tương thích cũ
BaseLinkProvider = BaseProvider
