from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Protocol

from cryptography import x509

from espresso_controller.models import AuthenticatedIdentity
from espresso_controller.smartcard.certificate import CertificateValidationError, CertificateValidator
from espresso_controller.smartcard.challenge import ChallengeError, ChallengeSigner, build_challenge, verify_signature
from espresso_controller.smartcard.reader import SmartcardReader


@dataclass(frozen=True)
class SmartcardAuthError(Exception):
    category: str
    message: str

    def __str__(self) -> str:
        return self.message


class SmartcardVerifier(Protocol):
    def is_card_present(self) -> bool: ...

    def authenticate(self, pin: str, timeout_seconds: int) -> AuthenticatedIdentity: ...


class FakeSmartcardVerifier:
    def __init__(
        self,
        card_present: bool = True,
        accepted_pin: str = "1234",
        identity: AuthenticatedIdentity | None = None,
        fail_certificate_validation: bool = False,
        fail_challenge_verification: bool = False,
    ) -> None:
        self.card_present = card_present
        self.accepted_pin = accepted_pin
        self.identity = identity or AuthenticatedIdentity(
            subject="CN=Fake User",
            issuer="CN=Fake CA",
            serial_number="01",
            certificate_fingerprint="fakefingerprint",
        )
        self.fail_certificate_validation = fail_certificate_validation
        self.fail_challenge_verification = fail_challenge_verification

    def is_card_present(self) -> bool:
        return self.card_present

    def authenticate(self, pin: str, timeout_seconds: int) -> AuthenticatedIdentity:
        del timeout_seconds
        if not self.card_present:
            raise SmartcardAuthError(category="card_absent", message="No smartcard detected")
        if pin != self.accepted_pin:
            raise SmartcardAuthError(category="invalid_pin", message="Authentication failed")
        if self.fail_certificate_validation:
            raise SmartcardAuthError(category="certificate_invalid", message="Authentication failed")
        if self.fail_challenge_verification:
            raise SmartcardAuthError(category="challenge_invalid", message="Authentication failed")
        return self.identity


class Pkcs11SmartcardVerifier:
    def __init__(
        self,
        reader: SmartcardReader,
        certificate_validator: CertificateValidator,
        challenge_signer: ChallengeSigner,
    ) -> None:
        self._reader = reader
        self._certificate_validator = certificate_validator
        self._challenge_signer = challenge_signer

    def is_card_present(self) -> bool:
        return self._reader.is_card_present()

    def authenticate(self, pin: str, timeout_seconds: int) -> AuthenticatedIdentity:
        if not self._reader.wait_for_card(timeout_seconds=timeout_seconds):
            raise SmartcardAuthError(category="card_timeout", message="Smartcard timeout")

        try:
            certificate_der = self._challenge_signer.get_certificate_der(pin)
            certificate = self._certificate_validator.validate(certificate_der)
        except CertificateValidationError as exc:
            raise SmartcardAuthError(category="certificate_invalid", message="Authentication failed") from exc
        except ChallengeError as exc:
            raise SmartcardAuthError(category="middleware_error", message="Authentication failed") from exc

        challenge = build_challenge()

        try:
            signature = self._challenge_signer.sign_challenge(challenge, pin)
            verify_signature(certificate, challenge, signature)
        except ChallengeError as exc:
            raise SmartcardAuthError(category="challenge_invalid", message="Authentication failed") from exc

        fingerprint = hashlib.sha256(certificate.tbs_certificate_bytes).hexdigest()
        return AuthenticatedIdentity(
            subject=certificate.subject.rfc4514_string(),
            issuer=certificate.issuer.rfc4514_string(),
            serial_number=hex(certificate.serial_number),
            certificate_fingerprint=fingerprint,
        )


class Sle4442SmartcardVerifier:
    """
    Verifier for SLE4442 memory cards.
    
    SLE4442 cards store only certificate data (no cryptographic capability).
    Authentication flow:
    1. Read certificate from card memory
    2. Validate certificate chain
    3. Sign challenge with server-side private key
    4. Verify signature with certificate public key
    """
    
    def __init__(
        self,
        reader: SmartcardReader,
        certificate_validator: CertificateValidator,
        server_signing_key_path: str,
    ) -> None:
        from espresso_controller.smartcard.sle4442 import (
            Sle4442Reader,
            ServerSigningKey,
            Sle4442VerifySignature,
        )
        
        self._reader = reader
        self._certificate_validator = certificate_validator
        self._sle4442_reader = Sle4442Reader(reader)
        self._server_key = ServerSigningKey(server_signing_key_path)
        self._server_key.load()  # Load key at init time
    
    def is_card_present(self) -> bool:
        return self._reader.is_card_present()
    
    def authenticate(self, pin: str, timeout_seconds: int) -> AuthenticatedIdentity:
        """
        Authenticate using SLE4442 card.
        
        Args:
            pin: Ignored for SLE4442 (card is memory-only)
            timeout_seconds: Timeout for card presence detection
            
        Returns:
            AuthenticatedIdentity if authentication succeeds
            
        Raises:
            SmartcardAuthError: If any step fails
        """
        from espresso_controller.smartcard.sle4442 import Sle4442VerifySignature
        
        # Wait for card presence
        if not self._reader.wait_for_card(timeout_seconds=timeout_seconds):
            raise SmartcardAuthError(
                category="card_timeout",
                message="SLE4442 card not detected within timeout"
            )
        
        # Read certificate from card
        card_data = self._sle4442_reader.read_certificate_from_card()
        
        # Validate certificate chain
        try:
            self._certificate_validator.validate(card_data.certificate_der)
        except CertificateValidationError as exc:
            raise SmartcardAuthError(
                category="certificate_invalid",
                message=f"Certificate validation failed: {exc}"
            ) from exc
        
        # Build and sign challenge with server key
        challenge = build_challenge()
        
        try:
            signature = self._server_key.sign_challenge(challenge)
            Sle4442VerifySignature.verify(
                card_data.certificate,
                challenge,
                signature
            )
        except SmartcardAuthError:
            raise
        except Exception as exc:
            raise SmartcardAuthError(
                category="challenge_invalid",
                message=f"Challenge verification failed: {exc}"
            ) from exc
        
        # Return authenticated identity
        fingerprint = hashlib.sha256(card_data.certificate_der).hexdigest()
        return AuthenticatedIdentity(
            subject=card_data.certificate.subject.rfc4514_string(),
            issuer=card_data.certificate.issuer.rfc4514_string(),
            serial_number=hex(card_data.serial_number),
            certificate_fingerprint=fingerprint,
        )
