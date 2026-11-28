"""Sliding-window rate limiter (in-process).

Good for one backend replica. With several replicas, move the counters to Redis
(same interface) or enforce at the gateway.
"""
import threading
import time
from collections import defaultdict, deque

from .errors import ApiError


class RateLimiter:
    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float = 60) -> None:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                retry = max(1, int(window_s - (now - q[0])))
                raise ApiError(429, "rate_limited", f"Too many requests. Try again in {retry}s.",
                               headers={"Retry-After": str(retry)})
            q.append(now)
            if len(self._hits) > 10_000:          # bound memory: drop idle keys
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] > window_s]:
                    del self._hits[k]
