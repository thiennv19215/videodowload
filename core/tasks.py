from rq import get_current_job

from core.lightweight_api import extract_video


def _set_job_stage(stage: str) -> None:
    job = get_current_job()
    if job is None:
        return
    job.meta["stage"] = stage
    job.save_meta()


def download_video_job(
    *,
    url: str,
    public_base_url: str = "",
) -> dict:
    _set_job_stage("extracting")
    result = {
        "success": True,
        **extract_video(
            url,
            public_base_url.rstrip("/"),
            stream_path="/api/partner/v1/stream",
        ),
    }
    _set_job_stage("completed")
    return result
