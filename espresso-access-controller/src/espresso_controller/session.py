from __future__ import annotations

import time
from dataclasses import replace
from math import ceil
from typing import Callable

from espresso_controller.models import PowerSession


class SessionManager:
    def __init__(
        self,
        allowed_durations: tuple[int, ...],
        now_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._allowed_durations = set(allowed_durations)
        self._now_fn = now_fn
        self._active_session: PowerSession | None = None

    def start_session(self, duration_seconds: int, source: str) -> PowerSession | None:
        self.expire_if_needed()
        if self._active_session is not None:
            return None
        if duration_seconds not in self._allowed_durations:
            raise ValueError("Invalid session duration")

        now = self._now_fn()
        session = PowerSession(
            start_monotonic=now,
            expires_monotonic=now + duration_seconds,
            duration_seconds=duration_seconds,
            source=source,  # type: ignore[arg-type]
        )
        self._active_session = session
        return session

    def stop_session(self) -> PowerSession | None:
        previous = self._active_session
        self._active_session = None
        return previous

    def expire_if_needed(self) -> PowerSession | None:
        if self._active_session is None:
            return None
        now = self._now_fn()
        if now >= self._active_session.expires_monotonic:
            return self.stop_session()
        return None

    def is_active(self) -> bool:
        self.expire_if_needed()
        return self._active_session is not None

    def remaining_seconds(self) -> int:
        self.expire_if_needed()
        if self._active_session is None:
            return 0
        remaining = self._active_session.expires_monotonic - self._now_fn()
        return max(0, int(ceil(remaining)))

    def active_session(self) -> PowerSession | None:
        self.expire_if_needed()
        if self._active_session is None:
            return None
        return replace(self._active_session)
