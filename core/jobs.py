import hashlib
import os
import uuid
from datetime import datetime
from typing import Any, Optional

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue, Retry
from rq.command import send_stop_job_command
from rq.exceptions import NoSuchJobError
from rq.job import Job

from core.registry import default_downloader


QUEUE_NAMES = ("tiktok", "youtube", "facebook", "douyin", "generic")


class QueueUnavailableError(RuntimeError):
    pass


class QueueCapacityError(RuntimeError):
    pass


class QueueStateError(RuntimeError):
    pass


def get_redis_connection() -> Redis:
    return Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        socket_connect_timeout=2,
        socket_timeout=2,
        health_check_interval=30,
        decode_responses=False,
    )


def queue_name_for_url(url: str) -> str:
    provider = default_downloader.get_provider_for_url(url)
    platform = provider.platform_name if provider else "generic"
    return platform if platform in QUEUE_NAMES else "generic"


def _job_id(url: str, idempotency_key: Optional[str]) -> str:
    if not idempotency_key:
        return f"download-{uuid.uuid4().hex}"
    digest = hashlib.sha256(f"{idempotency_key}:{url}".encode("utf-8")).hexdigest()
    return f"download-{digest}"


def _retry_policy() -> Optional[Retry]:
    max_retries = max(0, int(os.getenv("DOWNLOAD_JOB_MAX_RETRIES", "3")))
    if max_retries == 0:
        return None
    intervals = [
        max(0, int(value.strip()))
        for value in os.getenv("DOWNLOAD_JOB_RETRY_INTERVALS", "30,120,300").split(",")
        if value.strip()
    ]
    if not intervals:
        intervals = [30]
    return Retry(max=max_retries, interval=intervals)


def _existing_job(job_id: str, connection: Redis) -> Optional[Job]:
    try:
        return Job.fetch(job_id, connection=connection)
    except NoSuchJobError:
        return None


def enqueue_download_job(
    *,
    url: str,
    idempotency_key: Optional[str],
    public_base_url: str = "",
) -> Job:
    connection = get_redis_connection()
    queue_name = queue_name_for_url(url)
    job_id = _job_id(url, idempotency_key)

    try:
        connection.ping()
        existing = _existing_job(job_id, connection)
        if existing is not None:
            return existing

        max_queued_jobs = max(1, int(os.getenv("MAX_QUEUED_JOBS", "1000")))
        queued_count = sum(
            Queue(name, connection=connection).count for name in QUEUE_NAMES
        )
        if queued_count >= max_queued_jobs:
            raise QueueCapacityError("Hàng đợi tải video đang đầy")

        queue = Queue(queue_name, connection=connection)
        return queue.enqueue(
            "core.tasks.download_video_job",
            kwargs={
                "url": url,
                "public_base_url": public_base_url,
            },
            job_id=job_id,
            job_timeout=max(60, int(os.getenv("DOWNLOAD_JOB_TIMEOUT_SECONDS", "900"))),
            result_ttl=max(60, int(os.getenv("DOWNLOAD_RESULT_TTL_SECONDS", "3600"))),
            ttl=max(60, int(os.getenv("DOWNLOAD_JOB_QUEUE_TTL_SECONDS", "3600"))),
            failure_ttl=max(60, int(os.getenv("DOWNLOAD_FAILURE_TTL_SECONDS", "86400"))),
            retry=_retry_policy(),
            meta={
                "platform": queue_name,
                "stage": "queued",
            },
        )
    except QueueCapacityError:
        raise
    except RedisError as exc:
        raise QueueUnavailableError("Không thể kết nối Redis") from exc


def _isoformat(value: Optional[datetime]) -> Optional[str]:
    return value.isoformat() if value else None


def serialize_job(job: Job) -> dict[str, Any]:
    raw_status = job.get_status(refresh=True)
    status = getattr(raw_status, "value", str(raw_status))
    public_status = {
        "deferred": "queued",
        "scheduled": "queued",
        "started": "running",
        "finished": "completed",
        "stopped": "failed",
        "canceled": "canceled",
    }.get(status, status)

    response: dict[str, Any] = {
        "job_id": job.id,
        "status": public_status,
        "platform": job.meta.get("platform", "generic"),
        "stage": job.meta.get("stage", public_status),
        "created_at": _isoformat(job.created_at),
        "started_at": _isoformat(job.started_at),
        "ended_at": _isoformat(job.ended_at),
    }
    if public_status == "completed":
        response["result"] = job.result
    elif public_status == "failed":
        lines = [line.strip() for line in (job.exc_info or "").splitlines() if line.strip()]
        response["error"] = lines[-1][:500] if lines else "Tải video thất bại"
    return response


def get_download_job(job_id: str) -> Optional[Job]:
    connection = get_redis_connection()
    try:
        connection.ping()
        return _existing_job(job_id, connection)
    except RedisError as exc:
        raise QueueUnavailableError("Không thể kết nối Redis") from exc


def cancel_download_job(job_id: str) -> Optional[Job]:
    connection = get_redis_connection()
    try:
        connection.ping()
        job = _existing_job(job_id, connection)
        if job is None:
            return None

        raw_status = job.get_status(refresh=True)
        status = getattr(raw_status, "value", str(raw_status))
        if status == "started":
            send_stop_job_command(connection, job.id)
        elif status in {"queued", "deferred", "scheduled"}:
            job.cancel()
        elif status not in {"finished", "failed", "stopped", "canceled"}:
            raise QueueStateError(f"Không thể hủy job ở trạng thái {status}")
        job.refresh()
        return job
    except QueueStateError:
        raise
    except RedisError as exc:
        raise QueueUnavailableError("Không thể kết nối Redis") from exc
