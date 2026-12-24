"""A sliding-window rate limit per key: a user a minute (SPEC-005-R5), a user a day, a client
address a minute (SPEC-017-R6, R7)."""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimit:
    def __init__(self, allowed: int, window: float = 60,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._n, self._window, self._clock = allowed, window, clock
        self._seen: defaultdict[str, deque[float]] = defaultdict(deque)

    def _trim(self, key: str) -> deque[float]:
        now = self._clock()
        window = self._seen[key]
        while window and now - window[0] >= self._window:
            window.popleft()
        return window

    def allow(self, key: str) -> bool:
        window = self._trim(key)
        if len(window) >= self._n:
            return False
        window.append(self._clock())
        return True

    def retry_after(self, key: str) -> int:
        """Whole seconds until the oldest hit leaves the window; at least 1."""
        window = self._trim(key)
        if not window:
            return 1
        return max(1, math.ceil(window[0] + self._window - self._clock()))
