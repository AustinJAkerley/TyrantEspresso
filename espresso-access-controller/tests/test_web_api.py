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
def client(controller: AccessController) -> TestClient:
    app = create_web_app(
        controller=controller,
        authentication_timeout_seconds=5,
        failed_retry_delay_seconds=2,
        admin_token="test-admin-token",
    )
    return TestClient(app)


def test_get_status(client: TestClient, controller: AccessController) -> None:
    response = client.get("/api/status")
    assert response.status_code == 200
    data = response.json()
    assert data["state"] in {ControllerState.IDLE.value, ControllerState.CARD_PRESENT.value}
    assert data["card_present"] is True
    assert data["power_active"] is False


def test_authenticate_success(client: TestClient) -> None:
    response = client.post("/api/authenticate", json={"pin": "2222"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["identity"]["subject"] == "CN=Test User"


def test_authenticate_wrong_pin(client: TestClient) -> None:
    response = client.post("/api/authenticate", json={"pin": "0000"})
    assert response.status_code == 401


def test_authenticate_throttling(client: TestClient) -> None:
    client.post("/api/authenticate", json={"pin": "0000"})
    response = client.post("/api/authenticate", json={"pin": "0000"})
    assert response.status_code == 429


def test_start_session_success(client: TestClient) -> None:
    client.post("/api/authenticate", json={"pin": "2222"})
    response = client.post("/api/session/start", json={"duration_seconds": 180})
    assert response.status_code == 200
    assert response.json()["success"] is True


def test_start_session_without_auth(client: TestClient) -> None:
    response = client.post("/api/session/start", json={"duration_seconds": 180})
    assert response.status_code == 403


def test_start_session_invalid_duration(client: TestClient) -> None:
    client.post("/api/authenticate", json={"pin": "2222"})
    response = client.post("/api/session/start", json={"duration_seconds": 120})
    assert response.status_code == 422


def test_stop_session(client: TestClient, controller: AccessController) -> None:
    client.post("/api/authenticate", json={"pin": "2222"})
    client.post("/api/session/start", json={"duration_seconds": 180})
    assert controller.status()["power_active"] is True

    response = client.post("/api/session/stop")
    assert response.status_code == 200
    assert controller.status()["power_active"] is False


def test_pin_not_in_response(client: TestClient) -> None:
    response = client.post("/api/authenticate", json={"pin": "2222"})
    assert response.status_code == 200
    assert "pin" not in response.json()
    assert "2222" not in response.text
