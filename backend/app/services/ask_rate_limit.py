from collections import deque
from threading import Lock
from time import monotonic


ASK_RATE_LIMIT = 30
ASK_RATE_WINDOW_SECONDS = 60.0
MAX_TRACKED_USERS = 10_000


class UserRateLimiter:
    """Thread-safe, in-process sliding-window limiter keyed by authenticated user."""

    def __init__(
        self,
        *,
        limit: int = ASK_RATE_LIMIT,
        window_seconds: float = ASK_RATE_WINDOW_SECONDS,
    ) -> None:
        if limit < 1 or window_seconds <= 0:
            raise ValueError("Rate limit and window must be positive.")
        self._limit = limit
        self._window_seconds = window_seconds
        self._requests: dict[int, deque[float]] = {}
        self._lock = Lock()

    def check(self, user_id: int) -> int | None:
        """Return retry-after seconds when limited, otherwise record the request."""
        now = monotonic()
        window_start = now - self._window_seconds
        with self._lock:
            requests = self._requests.setdefault(user_id, deque())
            while requests and requests[0] <= window_start:
                requests.popleft()

            if len(requests) >= self._limit:
                return max(1, int(requests[0] + self._window_seconds - now + 0.999))

            requests.append(now)
            if len(self._requests) > MAX_TRACKED_USERS:
                self._discard_expired(now)
            return None

    def clear(self) -> None:
        with self._lock:
            self._requests.clear()

    def _discard_expired(self, now: float) -> None:
        window_start = now - self._window_seconds
        expired = [
            user_id
            for user_id, requests in self._requests.items()
            if not requests or requests[-1] <= window_start
        ]
        for user_id in expired:
            self._requests.pop(user_id, None)
        overflow = len(self._requests) - MAX_TRACKED_USERS
        if overflow > 0:
            oldest_users = sorted(
                self._requests,
                key=lambda user_id: self._requests[user_id][-1],
            )[:overflow]
            for user_id in oldest_users:
                self._requests.pop(user_id, None)


ask_rate_limiter = UserRateLimiter()
