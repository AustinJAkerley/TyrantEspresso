from __future__ import annotations

import logging

import pytest

from espresso_controller.controller import (
    AccessController,
    HardwareError,
    InvalidSessionDurationError,
    NotAuthorizedError,
    SessionAlreadyActiveError,
)
from espresso_controller.hardware.relay import FakeRelay
from espresso_controller.models import AuthenticatedIdentity
from espresso_controller.session import SessionManager
from espresso_controller.smartcard.verifier import FakeSmartcardVerifier


class FakeClock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FailOnTurnOnRelay(FakeRelay):
    def __init__(self) -> None:
        super().__init__()
        self.off_calls = 0

    def turn_on(self) -> None:
        raise OSError("simulated gpio error")

    def turn_off(self) -> None:
        self.off_calls += 1
        super().turn_off()


def build_controller(
    *,
    relay: FakeRelay | None = None,
    verifier: FakeSmartcardVerifier | None = None,
    clock: FakeClock | None = None,
) -> tuple[AccessController, FakeClock, FakeRelay, FakeSmartcardVerifier]:
    fake_clock = clock or FakeClock()
    fake_relay = relay or FakeRelay(initially_on=True)
    fake_verifier = verifier or FakeSmartcardVerifier(
        card_present=True,
        accepted_pin="9999",
        identity=AuthenticatedIdentity(
            subject="CN=Alice",
            issuer="CN=Test CA",
            serial_number="02",
            certificate_fingerprint="abc123",
        ),
    )

    controller = AccessController(
        relay=fake_relay,
        session_manager=SessionManager((180, 300), now_fn=fake_clock.monotonic),
        smartcard_verifier=fake_verifier,
        override_duration_seconds=180,
        authentication_validity_seconds=30,
        now_fn=fake_clock.monotonic,
        logger=logging.getLogger("test_controller"),
    )
    return controller, fake_clock, fake_relay, fake_verifier


def test_relay_off_at_startup() -> None:
    controller, _, relay, _ = build_controller()
    assert relay.is_on()
    controller.startup()
    assert not relay.is_on()


def test_successful_authentication_allows_session() -> None:
    controller, _, relay, _ = build_controller()
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)
    controller.start_session(180)
    assert relay.is_on()
    assert controller.status()["power_active"] is True


def test_failed_certificate_validation_blocks_session() -> None:
    verifier = FakeSmartcardVerifier(card_present=True, accepted_pin="9999", fail_certificate_validation=True)
    controller, _, relay, _ = build_controller(verifier=verifier)
    controller.startup()

    with pytest.raises(NotAuthorizedError):
        controller.authenticate("9999", timeout_seconds=2)

    assert not relay.is_on()


def test_failed_challenge_verification_blocks_session() -> None:
    verifier = FakeSmartcardVerifier(card_present=True, accepted_pin="9999", fail_challenge_verification=True)
    controller, _, relay, _ = build_controller(verifier=verifier)
    controller.startup()

    with pytest.raises(NotAuthorizedError):
        controller.authenticate("9999", timeout_seconds=2)

    assert not relay.is_on()


def test_stop_turns_power_off() -> None:
    controller, _, relay, _ = build_controller()
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)
    controller.start_session(180)
    assert relay.is_on()

    controller.stop_session()
    assert not relay.is_on()


def test_duplicate_start_requests_do_not_extend_session() -> None:
    controller, clock, relay, _ = build_controller()
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)
    controller.start_session(180)
    first_remaining = controller.status()["remaining_session_seconds"]

    clock.advance(20)
    with pytest.raises(SessionAlreadyActiveError):
        controller.start_session(300)

    after_duplicate_remaining = controller.status()["remaining_session_seconds"]
    assert relay.is_on()
    assert isinstance(first_remaining, int)
    assert isinstance(after_duplicate_remaining, int)
    assert after_duplicate_remaining < first_remaining
    assert after_duplicate_remaining <= 160


def test_invalid_duration_rejected() -> None:
    controller, _, _, _ = build_controller()
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)

    with pytest.raises(InvalidSessionDurationError):
        controller.start_session(60)


def test_session_cannot_start_after_auth_window_expires() -> None:
    controller, clock, _, _ = build_controller()
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)
    clock.advance(31)

    with pytest.raises(NotAuthorizedError):
        controller.start_session(180)


def test_gpio_exception_results_in_relay_off() -> None:
    relay = FailOnTurnOnRelay()
    controller, _, _, _ = build_controller(relay=relay)
    controller.startup()
    controller.authenticate("9999", timeout_seconds=2)

    with pytest.raises(HardwareError):
        controller.start_session(180)

    assert relay.off_calls >= 1


def test_pin_never_appears_in_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    verifier = FakeSmartcardVerifier(card_present=True, accepted_pin="1234")
    controller, _, _, _ = build_controller(verifier=verifier)
    controller.startup()

    with pytest.raises(NotAuthorizedError):
        controller.authenticate("SUPERSECRET", timeout_seconds=2)

    assert "SUPERSECRET" not in caplog.text
