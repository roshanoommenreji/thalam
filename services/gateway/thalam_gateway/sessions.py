"""Server-held sessions and the one-shot sign-in state. In memory: one process, one laptop.
A restart signs everybody out, which is the safe direction."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Identity:
    oid: str
    login: str  # preferred_username or email, lower-cased
    name: str


@dataclass
class Session:
    identity: Identity
    csrf: str
    expires: float  # the absolute end: use never moves it (SPEC-017-R2)
    born: float = 0.0
    seen: float = 0.0  # the last accepted request: the idle clock (SPEC-017-R1)


@dataclass(frozen=True)
class Pending:
    verifier: str
    nonce: str
    born: float


@dataclass
class Sessions:
    minutes: int = 480
    clock: Callable[[], float] = time.time
    idle_minutes: int = 30
    max_per_user: int = 3
    max_pending: int = 1000
    on_drop: Callable[[str, str], None] = lambda reason, oid: None  # (reason, oid), for the log
    _live: dict[str, Session] = field(default_factory=dict)
    _pending: dict[str, Pending] = field(default_factory=dict)

    def begin(self, verifier: str, nonce: str) -> str:
        now = self.clock()
        for old in [k for k, v in self._pending.items() if now - v.born > 600]:
            del self._pending[old]  # expired first, then the oldest (SPEC-017-R8)
        while len(self._pending) >= self.max_pending:
            del self._pending[next(iter(self._pending))]
        state = secrets.token_urlsafe(24)
        self._pending[state] = Pending(verifier, nonce, self.clock())
        return state

    def take_pending(self, state: str) -> Pending | None:
        """Single use: a state works once, and only for ten minutes."""
        found = self._pending.pop(state, None)
        if found is None or self.clock() - found.born > 600:
            return None
        return found

    def open(self, identity: Identity) -> tuple[str, Session]:
        sid = secrets.token_urlsafe(32)
        now = self.clock()
        mine = sorted((k for k, v in self._live.items() if v.identity.oid == identity.oid),
                      key=lambda k: self._live[k].born)
        for old in mine[: max(0, len(mine) - self.max_per_user + 1)]:
            self._end(old, "evicted")  # SPEC-017-R5
        made = Session(identity, secrets.token_urlsafe(24), now + self.minutes * 60, now, now)
        self._live[sid] = made
        return sid, made

    def get(self, sid: str | None) -> Session | None:
        found = self._live.get(sid or "")
        if found is None:
            return None
        now = self.clock()
        if now >= found.expires:
            self._end(sid or "", "expired")
            return None
        if now - found.seen >= self.idle_minutes * 60:
            self._end(sid or "", "idle")
            return None
        found.seen = now
        return found

    def _end(self, sid: str, reason: str) -> None:
        gone = self._live.pop(sid, None)
        if gone is not None:
            self.on_drop(reason, gone.identity.oid)

    def drop(self, sid: str | None) -> None:
        self._live.pop(sid or "", None)

    def drop_user(self, oid: str, reason: str) -> None:
        """Every session of one person (SPEC-017-R3)."""
        for sid in [k for k, v in self._live.items() if v.identity.oid == oid]:
            self._end(sid, reason)

    def pending_count(self) -> int:
        return len(self._pending)

    def __len__(self) -> int:
        return len(self._live)
