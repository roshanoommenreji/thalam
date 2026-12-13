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
    expires: float


@dataclass(frozen=True)
class Pending:
    verifier: str
    nonce: str
    born: float


@dataclass
class Sessions:
    minutes: int = 480
    clock: Callable[[], float] = time.time
    _live: dict[str, Session] = field(default_factory=dict)
    _pending: dict[str, Pending] = field(default_factory=dict)

    def begin(self, verifier: str, nonce: str) -> str:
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
        made = Session(identity, secrets.token_urlsafe(24), self.clock() + self.minutes * 60)
        self._live[sid] = made
        return sid, made

    def get(self, sid: str | None) -> Session | None:
        found = self._live.get(sid or "")
        if found is None:
            return None
        if self.clock() >= found.expires:
            self._live.pop(sid or "", None)
            return None
        return found

    def drop(self, sid: str | None) -> None:
        self._live.pop(sid or "", None)

    def __len__(self) -> int:
        return len(self._live)
