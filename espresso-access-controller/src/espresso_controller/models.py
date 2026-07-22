from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class ControllerState(StrEnum):
    IDLE = "IDLE"
    CARD_PRESENT = "CARD_PRESENT"
    AUTHENTICATING = "AUTHENTICATING"
    AUTHORIZED = "AUTHORIZED"
    POWER_ACTIVE = "POWER_ACTIVE"
    ERROR = "ERROR"


@dataclass(frozen=True)
class AuthenticatedIdentity:
    subject: str
    issuer: str
    serial_number: str
    certificate_fingerprint: str


@dataclass(frozen=True)
class PowerSession:
    start_monotonic: float
    expires_monotonic: float
    duration_seconds: int
    source: Literal["api", "override"]


@dataclass(frozen=True)
class AuthWindow:
    identity: AuthenticatedIdentity
    authenticated_at_monotonic: float
