import os
import hashlib
import threading
import time
from collections import defaultdict, deque

try:
    from redis import Redis
    from redis.exceptions import RedisError
except ImportError:  # Lite image intentionally has no Redis dependency.
    Redis = None

    class RedisError(Exception):
        pass


class RateLimitUnavailableError(RuntimeError):
    pass


class FixedWindowRateLimiter:
    """Giới hạn nhẹ theo IP trong một process, không cần Redis."""

    def __init__(
        self,
        env_name: str = "PUBLIC_RATE_LIMIT_PER_MINUTE",
        default_limit: int = 60,
    ) -> None:
        self._env_name = env_name
        self._default_limit = max(1, int(default_limit))
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int, int]:
        limit = max(1, int(os.getenv(self._env_name, str(self._default_limit))))
        window = 60.0
        now = time.monotonic()
        cutoff = now - window
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(window - (now - events[0])))
                return False, 0, retry_after
            events.append(now)
            remaining = max(0, limit - len(events))

            # Dọn các IP cũ để map không tăng mãi khi API public.
            if len(self._events) > 10_000:
                stale = [item_key for item_key, values in self._events.items() if not values or values[-1] <= cutoff]
                for item_key in stale:
                    self._events.pop(item_key, None)
            return True, remaining, 0


class DistributedFixedWindowRateLimiter:
    """Redis fixed-window limiter với fallback RAM cho local/Lite."""

    def __init__(self, env_name: str, default_limit: int, namespace: str) -> None:
        self._env_name = env_name
        self._default_limit = max(1, int(default_limit))
        self._namespace = namespace
        self._fallback = FixedWindowRateLimiter(env_name, default_limit)
        self._redis = None
        self._redis_url = ""

    def _connection(self):
        if os.getenv("RATE_LIMIT_BACKEND", "memory").strip().lower() != "redis":
            return None
        redis_url = os.getenv("REDIS_URL", "").strip()
        if not redis_url or Redis is None:
            if os.getenv("RATE_LIMIT_REDIS_REQUIRED", "false").lower() in {"true", "1", "yes"}:
                raise RateLimitUnavailableError("Redis rate limiter chưa sẵn sàng")
            return None
        if self._redis is None or redis_url != self._redis_url:
            self._redis_url = redis_url
            self._redis = Redis.from_url(
                redis_url,
                socket_connect_timeout=1,
                socket_timeout=1,
                health_check_interval=30,
                decode_responses=False,
            )
        return self._redis

    def check(self, key: str) -> tuple[bool, int, int]:
        connection = self._connection()
        if connection is None:
            return self._fallback.check(key)

        limit = max(1, int(os.getenv(self._env_name, str(self._default_limit))))
        now = int(time.time())
        retry_after = max(1, 60 - (now % 60))
        digest = hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:32]
        redis_key = f"video-downloader:rate:{self._namespace}:{now // 60}:{digest}"
        try:
            pipe = connection.pipeline(transaction=True)
            pipe.incr(redis_key)
            pipe.expire(redis_key, 120)
            count, _ = pipe.execute()
            current = int(count)
            return current <= limit, max(0, limit - current), retry_after if current > limit else 0
        except RedisError as exc:
            if os.getenv("RATE_LIMIT_REDIS_REQUIRED", "false").lower() in {"true", "1", "yes"}:
                raise RateLimitUnavailableError("Redis rate limiter bị gián đoạn") from exc
            return self._fallback.check(key)


public_api_limiter = DistributedFixedWindowRateLimiter(
    "PUBLIC_RATE_LIMIT_PER_MINUTE",
    120,
    "public-api",
)
public_stream_limiter = DistributedFixedWindowRateLimiter(
    "PUBLIC_STREAM_RATE_LIMIT_PER_MINUTE",
    120,
    "public-stream",
)
backend_api_limiter = DistributedFixedWindowRateLimiter(
    "BACKEND_RATE_LIMIT_PER_MINUTE",
    int(os.getenv("PARTNER_RATE_LIMIT_PER_MINUTE", "120")),
    "backend-api",
)
backend_batch_limiter = DistributedFixedWindowRateLimiter(
    "BACKEND_BATCH_RATE_LIMIT_PER_MINUTE",
    int(os.getenv("PARTNER_BATCH_RATE_LIMIT_PER_MINUTE", "10")),
    "backend-batch",
)

# Alias tương thích source code cũ.
partner_api_limiter = backend_api_limiter
partner_batch_limiter = backend_batch_limiter
