"""A sliding-window rate limit per user (SPEC-005-R5)."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimit:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._n, self._clock = per_minute, clock
        self._seen: defaultdict[str, deque[float]] = defaultdict(deque)

    def allow(self, user: str) -> bool:
        now = self._clock()
        window = self._seen[user]
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= self._n:
            return False
        window.append(now)
        return True
