from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient

from espresso_controller.controller import AccessController
from espresso_controller.hardware.relay import FakeRelay
from espresso_controller.models import AuthenticatedIdentity, ControllerState
from espresso_controller.session import SessionManager
from espresso_controller.smartcard.verifier import FakeSmartcardVerifier
from espresso_controller.web.app import create_web_app


class FakeClock:
    def __init__(self, start: float = 3_000.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def controller() -> AccessController:
    clock = FakeClock()
    relay = FakeRelay()
    verifier = FakeSmartcardVerifier(
        card_present=True,
        accepted_pin="2222",
        identity=AuthenticatedIdentity(
            subject="CN=Test User",
            issuer="CN=Test CA",
            serial_number="99",
            certificate_fingerprint="test1234",
        ),
    )

    ctrl = AccessController(
        relay=relay,
        session_manager=SessionManager((180, 300), now_fn=clock.monotonic),
        smartcard_verifier=verifier,
        override_duration_seconds=180,
        authentication_validity_seconds=30,
        now_fn=clock.monotonic,
        logger=logging.getLogger("test_web"),
    )
    ctrl.startup()
    return ctrl


@pytest.fixture
def client_basic(controller: AccessController) -> TestClient:
    app = create_web_app(
        controller=controller,
        authentication_timeout_seconds=5,
        failed_retry_delay_seconds=2,
    )
    return TestClient(app)


@pytest.fixture
def client_with_admin(controller: AccessController) -> TestClient:
    app = create_web_app(
        controller=controller,
        authentication_timeout_seconds=5,
        failed_retry_delay_seconds=2,
        admin_token="test-admin-token",
        step_ca_enabled=True,
    )
    return TestClient(app)


def test_get_status(client_basic: TestClient, controller: AccessController) -> None:
    response = client_basic.get("/api/status")
    assert response.status_code == 200
    data = response.json()
    assert data["state"] in {ControllerState.IDLE.value, ControllerState.CARD_PRESENT.value}
    assert data["card_present"] is True
    assert data["power_active"] is False


def test_authenticate_success(client_basic: TestClient) -> None:
    response = client_basic.post("/api/authenticate", json={"pin": "2222"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["identity"]["subject"] == "CN=Test User"


def test_authenticate_wrong_pin(client_basic: TestClient) -> None:
    response = client_basic.post("/api/authenticate", json={"pin": "0000"})
    assert response.status_code == 401


def test_authenticate_throttling(client_basic: TestClient) -> None:
    client_basic.post("/api/authenticate", json={"pin": "0000"})
    response = client_basic.post("/api/authenticate", json={"pin": "0000"})
    assert response.status_code == 429


def test_start_session_success(client_basic: TestClient) -> None:
    client_basic.post("/api/authenticate", json={"pin": "2222"})
    response = client_basic.post("/api/session/start", json={"duration_seconds": 180})
    assert response.status_code == 200
    assert response.json()["success"] is True


def test_start_session_without_auth(client_basic: TestClient) -> None:
    response = client_basic.post("/api/session/start", json={"duration_seconds": 180})
    assert response.status_code == 403


def test_start_session_invalid_duration(client_basic: TestClient) -> None:
    client_basic.post("/api/authenticate", json={"pin": "2222"})
    response = client_basic.post("/api/session/start", json={"duration_seconds": 120})
    assert response.status_code == 422


def test_stop_session(client_basic: TestClient, controller: AccessController) -> None:
    client_basic.post("/api/authenticate", json={"pin": "2222"})
    client_basic.post("/api/session/start", json={"duration_seconds": 180})
    assert controller.status()["power_active"] is True

    response = client_basic.post("/api/session/stop")
    assert response.status_code == 200
    assert controller.status()["power_active"] is False


def test_pin_not_in_response(client_basic: TestClient) -> None:
    response = client_basic.post("/api/authenticate", json={"pin": "2222"})
    assert response.status_code == 200
    assert "pin" not in response.json()
    assert "2222" not in response.text


def test_issue_certificate_without_auth(client_with_admin: TestClient) -> None:
    response = client_with_admin.post(
        "/api/admin/certificates/issue",
        json={"common_name": "test-user", "duration_hours": 8760},
    )
    assert response.status_code == 401


def test_issue_certificate_with_wrong_token(client_with_admin: TestClient) -> None:
    response = client_with_admin.post(
        "/api/admin/certificates/issue",
        headers={"Authorization": "Bearer wrong-token"},
        json={"common_name": "test-user", "duration_hours": 8760},
    )
    assert response.status_code == 403


def test_issue_certificate_step_ca_disabled(client_basic: TestClient) -> None:
    # When Step-CA is not enabled, the token verification fails first (403)
    # because client_basic uses the default "change-me" token
    response = client_basic.post(
        "/api/admin/certificates/issue",
        headers={"Authorization": "Bearer test-admin-token"},
        json={"common_name": "test-user", "duration_hours": 8760},
    )
    assert response.status_code == 403


def test_issue_certificate_step_ca_unavailable(client_with_admin: TestClient) -> None:
    # With correct token but Step-CA URL unavailable, should get 500
    response = client_with_admin.post(
        "/api/admin/certificates/issue",
        headers={"Authorization": "Bearer test-admin-token"},
        json={"common_name": "test-user", "duration_hours": 8760},
    )
    # Will fail because Step-CA is not actually running
    assert response.status_code == 500


# ========================================================================
# Smartcard Inspection Tests
# ========================================================================


def test_smartcard_info_requires_auth(client_basic: TestClient) -> None:
    response = client_basic.get("/api/admin/smartcard/info")
    assert response.status_code == 401  # Unauthorized


def test_smartcard_info_invalid_token(client_basic: TestClient) -> None:
    response = client_basic.get(
        "/api/admin/smartcard/info",
        headers={"Authorization": "Bearer wrong-token"}
    )
    assert response.status_code == 403  # Forbidden


def test_smartcard_info_valid_token(client_with_admin: TestClient) -> None:
    # Valid token and real PC/SC reader should work
    response = client_with_admin.get(
        "/api/admin/smartcard/info",
        headers={"Authorization": "Bearer test-admin-token"}
    )
    assert response.status_code == 200
    data = response.json()
    # Should have card info fields
    assert "card_present" in data or "reader" in data


def test_smartcard_info_missing_auth_header(client_basic: TestClient) -> None:
    response = client_basic.get(
        "/api/admin/smartcard/info",
        headers={}  # No Authorization header
    )
    assert response.status_code == 401


def test_smartcard_info_malformed_auth_header(client_basic: TestClient) -> None:
    response = client_basic.get(
        "/api/admin/smartcard/info",
        headers={"Authorization": "InvalidFormat"}  # Missing "Bearer " prefix
    )
    assert response.status_code == 401
