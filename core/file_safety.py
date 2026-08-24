import os
import re
import uuid
from pathlib import Path
from typing import Optional


_SAFE_STEM_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def _safe_stem(value: str) -> str:
    cleaned = _SAFE_STEM_RE.sub("_", str(value or "").strip()).strip("._-")
    return cleaned[:120] or "video"


def build_output_path(
    dest_dir: str,
    *,
    default_stem: str,
    custom_filename: Optional[str] = None,
) -> str:
    """Create a unique MP4 path that cannot escape the destination directory."""
    root = Path(dest_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)

    if custom_filename:
        raw_name = str(custom_filename).strip()
        candidate_name = Path(raw_name)
        if (
            not raw_name
            or candidate_name.is_absolute()
            or candidate_name.name != raw_name
            or "/" in raw_name
            or "\\" in raw_name
        ):
            raise ValueError("Tên file tùy chỉnh không hợp lệ")
        filename = _safe_stem(candidate_name.stem) + ".mp4"
    else:
        filename = f"{_safe_stem(default_stem)}_{uuid.uuid4().hex[:12]}.mp4"

    output_path = (root / filename).resolve()
    if os.path.commonpath([str(root), str(output_path)]) != str(root):
        raise ValueError("Đường dẫn file nằm ngoài thư mục tải xuống")
    return str(output_path)


def relative_download_path(file_path: str, download_root: str) -> str:
    """Return a POSIX relative path only when the file is inside download_root."""
    root = Path(download_root).expanduser().resolve()
    resolved = Path(file_path).expanduser().resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise ValueError("File kết quả nằm ngoài thư mục tải xuống") from exc
