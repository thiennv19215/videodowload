from abc import ABC, abstractmethod


class LinkProviderError(RuntimeError):
    """Một provider không thể bóc link tải từ URL đã nhận."""


class BaseLinkProvider(ABC):
    """Adapter cho một bên cung cấp link tải trực tiếp."""

    name = "base"
    platform = "generic"
    parallel_group: str | None = None

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        pass

    @abstractmethod
    def extract(self, url: str) -> dict:
        """Trả metadata theo shape gần với yt-dlp, tuyệt đối không tải file."""
