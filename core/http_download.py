import os
from typing import BinaryIO, Optional


class DownloadTooLargeError(ValueError):
    pass


def max_download_bytes() -> int:
    max_mb = max(1, int(os.getenv("MAX_VIDEO_SIZE_MB", "1024")))
    return max_mb * 1024 * 1024


def stream_response_to_file(
    response: BinaryIO,
    destination: str,
    *,
    limit_bytes: Optional[int] = None,
) -> int:
    """Stream an HTTP response to disk while enforcing a hard size limit."""
    byte_limit = limit_bytes or max_download_bytes()
    content_length = response.headers.get("Content-Length")
    if content_length:
        try:
            declared_length = int(content_length)
        except (TypeError, ValueError):
            declared_length = None
        if declared_length is not None and declared_length > byte_limit:
            raise DownloadTooLargeError("Video vượt quá giới hạn dung lượng")

    written = 0
    try:
        with open(destination, "wb") as output_file:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > byte_limit:
                    raise DownloadTooLargeError("Video vượt quá giới hạn dung lượng")
                output_file.write(chunk)
    except Exception:
        try:
            os.remove(destination)
        except OSError:
            pass
        raise
    return written
