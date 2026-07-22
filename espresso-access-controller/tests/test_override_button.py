from __future__ import annotations

import logging

from espresso_controller.controller import AccessController
from espresso_controller.hardware.override_button import FakeOverrideButton
from espresso_controller.hardware.relay import FakeRelay
from espresso_controller.session import SessionManager
from espresso_controller.smartcard.verifier import FakeSmartcardVerifier


class FakeClock:
    def __init__(self, start: float = 2_000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_override_button_starts_configured_session() -> None:
    clock = FakeClock()
    relay = FakeRelay()
    controller = AccessController(
        relay=relay,
        session_manager=SessionManager((180, 300), now_fn=clock.monotonic),
        smartcard_verifier=FakeSmartcardVerifier(card_present=False),
        override_duration_seconds=180,
        authentication_validity_seconds=30,
        now_fn=clock.monotonic,
        logger=logging.getLogger("test_override"),
    )

    button = FakeOverrideButton(on_press=controller.handle_override_press)

    controller.startup()
    button.press()

    status = controller.status()
    assert relay.is_on()
    assert status["power_active"] is True
    assert status["remaining_session_seconds"] == 180


def test_override_presses_do_not_extend_active_session() -> None:
    clock = FakeClock()
    relay = FakeRelay()
    controller = AccessController(
        relay=relay,
        session_manager=SessionManager((180, 300), now_fn=clock.monotonic),
        smartcard_verifier=FakeSmartcardVerifier(card_present=False),
        override_duration_seconds=180,
        authentication_validity_seconds=30,
        now_fn=clock.monotonic,
        logger=logging.getLogger("test_override"),
    )

    button = FakeOverrideButton(on_press=controller.handle_override_press)
    controller.startup()

    button.press()
    clock.advance(20)
    button.press()

    status = controller.status()
    assert status["remaining_session_seconds"] <= 160
