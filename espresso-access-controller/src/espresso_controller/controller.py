from __future__ import annotations

import logging
import time
from typing import Callable

from espresso_controller.hardware.relay import Relay
from espresso_controller.models import AuthWindow, AuthenticatedIdentity, ControllerState
from espresso_controller.session import SessionManager
from espresso_controller.smartcard.verifier import (
    SmartcardAuthError,
    SmartcardVerifier,
)


class ControllerError(Exception):
    pass


class NotAuthorizedError(ControllerError):
    pass


class SessionAlreadyActiveError(ControllerError):
    pass


class InvalidSessionDurationError(ControllerError):
    pass


class HardwareError(ControllerError):
    pass


class AccessController:
    def __init__(
        self,
        relay: Relay,
        session_manager: SessionManager,
        smartcard_verifier: SmartcardVerifier,
        override_duration_seconds: int,
        authentication_validity_seconds: int,
        now_fn: Callable[[], float] = time.monotonic,
        logger: logging.Logger | None = None,
    ) -> None:
        self._relay = relay
        self._session_manager = session_manager
        self._smartcard_verifier = smartcard_verifier
        self._override_duration_seconds = override_duration_seconds
        self._authentication_validity_seconds = authentication_validity_seconds
        self._now_fn = now_fn
        self._logger = logger or logging.getLogger(__name__)

        self._state = ControllerState.IDLE
        self._card_present = False
        self._auth_window: AuthWindow | None = None
        self._last_error: str | None = None

    def startup(self) -> None:
        self._safe_turn_off_relay("startup")
        self._state = ControllerState.IDLE
        self._logger.info(
            "Application startup",
            extra={"event_type": "app_startup", "details": {"relay_on": self._relay.is_on()}},
        )

    def shutdown(self) -> None:
        self.stop_session("shutdown")
        self._safe_turn_off_relay("shutdown")
        self._logger.info("Application shutdown", extra={"event_type": "app_shutdown", "details": {}})

    def poll_card_presence(self) -> bool:
        present = self._smartcard_verifier.is_card_present()
        if present and not self._card_present:
            self._logger.info("Smartcard inserted", extra={"event_type": "card_inserted", "details": {}})
        if not present and self._card_present:
            self._logger.info("Smartcard removed", extra={"event_type": "card_removed", "details": {}})
            self._auth_window = None
        self._card_present = present

        if self._state != ControllerState.POWER_ACTIVE:
            if present:
                self._state = ControllerState.CARD_PRESENT
            elif self._state != ControllerState.ERROR:
                self._state = ControllerState.IDLE

        return present

    def authenticate(self, pin: str, timeout_seconds: int) -> AuthenticatedIdentity:
        self.poll_card_presence()
        if not self._card_present:
            raise NotAuthorizedError("No smartcard detected")

        self._state = ControllerState.AUTHENTICATING
        pin_buffer = pin

        try:
            identity = self._smartcard_verifier.authenticate(pin_buffer, timeout_seconds)
            self._auth_window = AuthWindow(identity=identity, authenticated_at_monotonic=self._now_fn())
            self._state = ControllerState.AUTHORIZED
            self._last_error = None
            self._logger.info(
                "Authentication success",
                extra={
                    "event_type": "auth_success",
                    "details": {
                        "subject": identity.subject,
                        "issuer": identity.issuer,
                        "serial_number": identity.serial_number,
                        "fingerprint": identity.certificate_fingerprint,
                    },
                },
            )
            return identity
        except SmartcardAuthError as exc:
            self._auth_window = None
            self._state = ControllerState.ERROR
            self._last_error = "Authentication failed"
            self._logger.warning(
                "Authentication failed",
                extra={"event_type": "auth_failure", "details": {"category": exc.category}},
            )
            raise NotAuthorizedError("Authentication failed") from exc
        finally:
            pin_buffer = ""
            pin = ""

    def start_session(self, duration_seconds: int, source: str = "api") -> None:
        self._check_for_expired_session()

        if self._session_manager.is_active():
            raise SessionAlreadyActiveError("A power session is already active")

        if source != "override" and not self._is_auth_window_valid():
            raise NotAuthorizedError("Smartcard authentication required")

        try:
            self._relay.turn_on()
            session = self._session_manager.start_session(duration_seconds, source=source)
        except ValueError as exc:
            self._safe_turn_off_relay("invalid_duration")
            raise InvalidSessionDurationError("Invalid session duration") from exc
        except Exception as exc:
            self._safe_turn_off_relay("relay_error")
            self._state = ControllerState.ERROR
            self._last_error = "Hardware error"
            self._logger.error(
                "Hardware error",
                extra={"event_type": "hardware_error", "details": {"operation": "start_session"}},
            )
            raise HardwareError("Relay hardware error") from exc

        if session is None:
            self._safe_turn_off_relay("duplicate_session")
            raise SessionAlreadyActiveError("A power session is already active")

        self._state = ControllerState.POWER_ACTIVE
        self._last_error = None
        self._logger.info(
            "Session started",
            extra={
                "event_type": "session_started",
                "details": {"duration_seconds": duration_seconds, "source": source},
            },
        )

    def stop_session(self, reason: str = "manual") -> None:
        stopped = self._session_manager.stop_session()
        self._safe_turn_off_relay("stop")

        if stopped is not None:
            self._logger.info(
                "Session stopped",
                extra={"event_type": "session_stopped", "details": {"reason": reason}},
            )

        if self._is_auth_window_valid():
            self._state = ControllerState.AUTHORIZED
        else:
            self._state = ControllerState.IDLE

    def handle_override_press(self) -> bool:
        self._check_for_expired_session()
        if self._session_manager.is_active():
            return False
        self.start_session(self._override_duration_seconds, source="override")
        self._logger.info(
            "Override button used",
            extra={"event_type": "override_used", "details": {"duration_seconds": self._override_duration_seconds}},
        )
        return True

    def tick(self) -> None:
        self._check_for_expired_session()

    def status(self) -> dict[str, object]:
        self._check_for_expired_session()
        self.poll_card_presence()
        identity_subject = self._auth_window.identity.subject if self._auth_window else None
        return {
            "state": self._state,
            "card_present": self._card_present,
            "power_active": self._session_manager.is_active(),
            "remaining_session_seconds": self._session_manager.remaining_seconds(),
            "authenticated_subject": identity_subject,
            "error": self._last_error,
        }

    def _check_for_expired_session(self) -> None:
        expired = self._session_manager.expire_if_needed()
        if expired is None:
            return
        self._safe_turn_off_relay("expired")
        self._logger.info(
            "Session expired",
            extra={"event_type": "session_expired", "details": {"duration_seconds": expired.duration_seconds}},
        )
        if self._is_auth_window_valid():
            self._state = ControllerState.AUTHORIZED
        else:
            self._state = ControllerState.IDLE

    def _is_auth_window_valid(self) -> bool:
        if self._auth_window is None:
            return False
        age = self._now_fn() - self._auth_window.authenticated_at_monotonic
        if age > self._authentication_validity_seconds:
            self._auth_window = None
            return False
        return True

    def _safe_turn_off_relay(self, reason: str) -> None:
        try:
            self._relay.turn_off()
            self._logger.info(
                "Relay turned off",
                extra={"event_type": "relay_state_changed", "details": {"state": "off", "reason": reason}},
            )
        except Exception:
            self._logger.error(
                "Hardware error",
                extra={"event_type": "hardware_error", "details": {"operation": "turn_off", "reason": reason}},
            )
