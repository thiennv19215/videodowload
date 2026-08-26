import os
import threading
import time
from collections import defaultdict, deque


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

    def check(self, key: str, *, cost: int = 1) -> tuple[bool, int, int]:
        limit = max(1, int(os.getenv(self._env_name, str(self._default_limit))))
        request_cost = max(1, int(cost))
        window = 60.0
        now = time.monotonic()
        cutoff = now - window
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if request_cost > limit or len(events) + request_cost > limit:
                retry_after = (
                    max(1, int(window - (now - events[0])))
                    if events
                    else int(window)
                )
                return False, 0, retry_after
            events.extend([now] * request_cost)
            remaining = max(0, limit - len(events))

            # Dọn các IP cũ để map không tăng mãi khi API public.
            if len(self._events) > 10_000:
                stale = [item_key for item_key, values in self._events.items() if not values or values[-1] <= cutoff]
                for item_key in stale:
                    self._events.pop(item_key, None)
            return True, remaining, 0


public_api_limiter = FixedWindowRateLimiter(
    "PUBLIC_RATE_LIMIT_PER_MINUTE",
    120,
)
public_stream_limiter = FixedWindowRateLimiter(
    "PUBLIC_STREAM_RATE_LIMIT_PER_MINUTE",
    120,
)
public_batch_limiter = FixedWindowRateLimiter(
    "PUBLIC_BATCH_URLS_PER_MINUTE",
    50,
)
backend_api_limiter = FixedWindowRateLimiter(
    "BACKEND_RATE_LIMIT_PER_MINUTE",
    int(os.getenv("PARTNER_RATE_LIMIT_PER_MINUTE", "120")),
)
backend_batch_limiter = FixedWindowRateLimiter(
    "BACKEND_BATCH_URLS_PER_MINUTE",
    200,
)

# Alias tương thích source code cũ.
partner_api_limiter = backend_api_limiter
partner_batch_limiter = backend_batch_limiter
