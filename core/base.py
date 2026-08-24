from abc import ABC, abstractmethod
from typing import List, Optional
from .models import DownloadResult


class BaseDownloader(ABC):
    """
    Lớp cơ sở trừu tượng cho mọi bộ tải video theo nền tảng.
    Mỗi nền tảng (TikTok, Douyin, Facebook, YouTube...) sẽ kế thừa từ lớp này.
    """
    platform_name: str = "generic"

    @abstractmethod
    def can_handle(self, url: str) -> bool:
        """
        Kiểm tra xem URL đầu vào có thuộc về nền tảng này hay không.
        Trả về True nếu class này xử lý được link.
        """
        pass

    @abstractmethod
    def download(
        self,
        url: str,
        dest_dir: str = "./downloads",
        custom_filename: Optional[str] = None,
        *,
        prefer_single_file: bool = False,
        **kwargs,
    ) -> DownloadResult:
        """
        Thực hiện tải video về dest_dir và trả về đối tượng DownloadResult thống nhất.
        """
        pass

    def get_channel_videos(
        self,
        username_or_url: str,
        limit: int = 10,
        **kwargs,
    ) -> List[str]:
        """
        (Tùy chọn) Bóc tách danh sách ID/URL video mới nhất từ trang profile kênh.
        Mặc định trả về danh sách rỗng nếu nền tảng không hỗ trợ quét kênh.
        """
        return []
