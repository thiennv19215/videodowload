import os
from urllib.parse import quote

from core.file_safety import relative_download_path
from core.registry import default_downloader


DOWNLOAD_DIR = os.getenv("DOWNLOAD_DIR", "./downloads")


class DownloadFailedError(RuntimeError):
    pass


def local_download_url(file_path: str) -> str:
    relative_path = relative_download_path(file_path, DOWNLOAD_DIR)
    relative_url = f"/files/{quote(relative_path, safe='/')}"
    public_base_url = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    return f"{public_base_url}{relative_url}" if public_base_url else relative_url


def publish_download_result(item: dict) -> dict:
    result = dict(item)
    file_path = result.pop("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return result

    local_url = local_download_url(file_path)
    result["local_download_url"] = local_url
    result["download_url"] = local_url

    return result


def execute_download(
    *,
    url: str,
    prefer_single_file: bool = False,
) -> dict:
    download_result = default_downloader.download(
        url=url,
        dest_dir=DOWNLOAD_DIR,
        prefer_single_file=prefer_single_file,
    )
    if not download_result.success:
        raise DownloadFailedError(
            download_result.error or "Không thể tải video từ URL này"
        )

    return publish_download_result(download_result.to_dict())
