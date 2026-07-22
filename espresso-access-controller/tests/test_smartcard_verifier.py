from __future__ import annotations

import pytest

from espresso_controller.models import AuthenticatedIdentity
from espresso_controller.smartcard.verifier import FakeSmartcardVerifier, SmartcardAuthError


def test_fake_verifier_accepts_valid_identity() -> None:
    verifier = FakeSmartcardVerifier(
        card_present=True,
        accepted_pin="1111",
        identity=AuthenticatedIdentity(
            subject="CN=Valid",
            issuer="CN=CA",
            serial_number="A1",
            certificate_fingerprint="ff",
        ),
    )

    identity = verifier.authenticate("1111", timeout_seconds=5)
    assert identity.subject == "CN=Valid"


def test_fake_verifier_rejects_certificate_failure() -> None:
    verifier = FakeSmartcardVerifier(card_present=True, accepted_pin="1111", fail_certificate_validation=True)

    with pytest.raises(SmartcardAuthError):
        verifier.authenticate("1111", timeout_seconds=5)


def test_fake_verifier_rejects_challenge_failure() -> None:
    verifier = FakeSmartcardVerifier(card_present=True, accepted_pin="1111", fail_challenge_verification=True)

    with pytest.raises(SmartcardAuthError):
        verifier.authenticate("1111", timeout_seconds=5)
