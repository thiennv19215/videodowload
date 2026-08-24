import os
import signal
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Tuple, Optional

COMBINED_MP4_FORMAT = "best[ext=mp4][vcodec!=none][acodec!=none]"
SPLIT_AV_FORMAT = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio"


@dataclass(frozen=True)
class YtDlpRunResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False

    @property
    def succeeded(self) -> bool:
        return not self.timed_out and self.returncode == 0


def format_attempts(prefer_single_file: bool) -> List[Tuple[str, Optional[str]]]:
    combined = (COMBINED_MP4_FORMAT, None)
    split = (SPLIT_AV_FORMAT, "mp4")
    return [combined, split] if prefer_single_file else [split, combined]


def _terminate_process_tree(process: subprocess.Popen) -> None:
    """Diệt tận gốc yt-dlp và toàn bộ tiến trình con FFmpeg khi bị timeout."""
    if process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
        try:
            process.kill()
        except OSError:
            pass


def check_video_stream(file_path: str) -> bool:
    """Kiểm tra file tải về có luồng video hợp lệ bằng ffprobe (nếu có) hoặc kiểm tra dung lượng."""
    if not file_path or not os.path.exists(file_path):
        return False
    size = os.path.getsize(file_path)
    if size < 10_000:
        return False
    if not shutil.which("ffprobe"):
        return size > 10_000
    try:
        cmd = [
            "ffprobe", "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            file_path
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        return res.returncode == 0 and "video" in res.stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return False


def run_ytdlp_download(
    url: str,
    output_path: str,
    *,
    format_selector: str = COMBINED_MP4_FORMAT,
    user_agent: Optional[str] = None,
    referer: Optional[str] = None,
    socket_timeout: int = 15,
    timeout_seconds: float = 60.0,
    cookies_file: Optional[str] = None,
    merge_output_format: Optional[str] = None,
) -> YtDlpRunResult:
    """Thực thi yt-dlp tải video có giới hạn thời gian chạy và thu dọn tiến trình."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist",
        "--socket-timeout", str(socket_timeout),
        "-f", format_selector,
        "-o", output_path,
        "--no-continue",
        "--retries", os.getenv("YTDLP_RETRIES", "3"),
        "--fragment-retries", os.getenv("YTDLP_FRAGMENT_RETRIES", "3"),
        "--max-filesize", f"{max(1, int(os.getenv('MAX_VIDEO_SIZE_MB', '1024')))}M",
    ]
    max_duration = max(0, int(os.getenv("MAX_VIDEO_DURATION_SECONDS", "0")))
    if max_duration:
        cmd.extend(["--match-filter", f"duration <= {max_duration}"])
    if merge_output_format:
        cmd.extend(["--merge-output-format", merge_output_format])
    if user_agent:
        cmd.extend(["--user-agent", user_agent])
    if referer:
        cmd.extend(["--referer", referer])
    if cookies_file and os.path.exists(cookies_file) and os.path.getsize(cookies_file) > 10:
        cmd.extend(["--cookies", cookies_file])

    cmd.append(url)

    popen_kwargs = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "stdin": subprocess.DEVNULL,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        popen_kwargs["preexec_fn"] = os.setsid

    process = subprocess.Popen(cmd, **popen_kwargs)
    try:
        stdout, stderr = process.communicate(timeout=max(1.0, float(timeout_seconds)))
        return YtDlpRunResult(
            returncode=process.returncode,
            stdout=stdout or "",
            stderr=stderr or "",
            timed_out=False,
        )
    except subprocess.TimeoutExpired:
        _terminate_process_tree(process)
        stdout, stderr = process.communicate()
        return YtDlpRunResult(
            returncode=-1,
            stdout=stdout or "",
            stderr=stderr or "yt-dlp process execution timed out",
            timed_out=True,
        )
