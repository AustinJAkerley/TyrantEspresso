from __future__ import annotations

import secrets
from dataclasses import dataclass

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa


class ChallengeError(Exception):
    pass


class ChallengeSigner:
    def get_certificate_der(self, pin: str) -> bytes: ...

    def sign_challenge(self, challenge: bytes, pin: str) -> bytes: ...


def build_challenge(size: int = 32) -> bytes:
    return secrets.token_bytes(size)


def verify_signature(certificate: x509.Certificate, challenge: bytes, signature: bytes) -> None:
    public_key = certificate.public_key()

    try:
        if isinstance(public_key, rsa.RSAPublicKey):
            public_key.verify(signature, challenge, padding.PKCS1v15(), certificate.signature_hash_algorithm)
            return
        if isinstance(public_key, ec.EllipticCurvePublicKey):
            public_key.verify(signature, challenge, ec.ECDSA(certificate.signature_hash_algorithm))
            return
    except Exception as exc:
        raise ChallengeError("Challenge signature verification failed") from exc

    raise ChallengeError("Unsupported public key type for challenge verification")


@dataclass(frozen=True)
class Pkcs11ChallengeSigner(ChallengeSigner):
    module_path: str
    token_label: str
    certificate_label: str
    private_key_label: str

    def get_certificate_der(self, pin: str) -> bytes:
        del pin
        with self._session(read_only=True) as session:
            try:
                import pkcs11
            except Exception as exc:  # pragma: no cover
                raise ChallengeError("python-pkcs11 module is unavailable") from exc

            cert_obj = session.get_objects(
                {
                    pkcs11.Attribute.CLASS: pkcs11.ObjectClass.CERTIFICATE,
                    pkcs11.Attribute.LABEL: self.certificate_label,
                }
            )
            certificate = next(iter(cert_obj), None)
            if certificate is None:
                raise ChallengeError("Certificate object not found in token")
            value = certificate[pkcs11.Attribute.VALUE]
            if not isinstance(value, (bytes, bytearray)):
                raise ChallengeError("Certificate value type is invalid")
            return bytes(value)

    def sign_challenge(self, challenge: bytes, pin: str) -> bytes:
        with self._session(read_only=False, pin=pin) as session:
            try:
                import pkcs11
            except Exception as exc:  # pragma: no cover
                raise ChallengeError("python-pkcs11 module is unavailable") from exc

            key_obj = session.get_objects(
                {
                    pkcs11.Attribute.CLASS: pkcs11.ObjectClass.PRIVATE_KEY,
                    pkcs11.Attribute.LABEL: self.private_key_label,
                }
            )
            private_key = next(iter(key_obj), None)
            if private_key is None:
                raise ChallengeError("Private key object not found in token")

            try:
                return bytes(private_key.sign(challenge, mechanism=pkcs11.Mechanism.SHA256_RSA_PKCS))
            except Exception as exc:
                # TODO: Some card middleware requires card-specific mechanism/APDU handling.
                # Configure alternative mechanisms for EC cards or vendor modules as needed.
                raise ChallengeError("PKCS#11 signing failed") from exc

    def _session(self, read_only: bool, pin: str | None = None):
        try:
            import pkcs11
        except Exception as exc:  # pragma: no cover
            raise ChallengeError("python-pkcs11 module is unavailable") from exc

        lib = pkcs11.lib(self.module_path)
        token = lib.get_token(token_label=self.token_label)
        return token.open(user_pin=pin, rw=not read_only)
