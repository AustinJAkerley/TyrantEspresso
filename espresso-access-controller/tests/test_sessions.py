from __future__ import annotations

from espresso_controller.session import SessionManager


class FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_three_minute_session_expires() -> None:
    clock = FakeClock()
    manager = SessionManager((180, 300), now_fn=clock.monotonic)

    session = manager.start_session(180, source="api")
    assert session is not None
    assert manager.is_active()

    clock.advance(180)
    assert manager.expire_if_needed() is not None
    assert not manager.is_active()


def test_five_minute_session_expires() -> None:
    clock = FakeClock()
    manager = SessionManager((180, 300), now_fn=clock.monotonic)

    session = manager.start_session(300, source="api")
    assert session is not None
    assert manager.is_active()

    clock.advance(300)
    assert manager.expire_if_needed() is not None
    assert not manager.is_active()
