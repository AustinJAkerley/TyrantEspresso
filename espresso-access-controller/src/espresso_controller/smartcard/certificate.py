from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import ec, padding


class CertificateValidationError(Exception):
    pass


@dataclass(frozen=True)
class CertificateValidator:
    ca_bundle_path: str
    required_eku: str
    required_policy_oid: str = ""

    def validate(self, certificate_der: bytes) -> x509.Certificate:
        certificate = x509.load_der_x509_certificate(certificate_der)
        now = datetime.now(UTC)

        if certificate.not_valid_before_utc > now or certificate.not_valid_after_utc < now:
            raise CertificateValidationError("Certificate is not currently valid")

        self._validate_eku(certificate)
        self._validate_policy(certificate)
        self._validate_chain(certificate)
        return certificate

    def _validate_eku(self, certificate: x509.Certificate) -> None:
        if not self.required_eku:
            return
        oid = x509.ObjectIdentifier(self.required_eku)
        try:
            eku = certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        except x509.ExtensionNotFound as exc:
            raise CertificateValidationError("Missing EKU extension") from exc
        if oid not in eku:
            raise CertificateValidationError("Required EKU missing")

    def _validate_policy(self, certificate: x509.Certificate) -> None:
        if not self.required_policy_oid:
            return
        required = x509.ObjectIdentifier(self.required_policy_oid)
        try:
            policies = certificate.extensions.get_extension_for_class(x509.CertificatePolicies).value
        except x509.ExtensionNotFound as exc:
            raise CertificateValidationError("Missing certificate policies extension") from exc

        if required not in [policy.policy_identifier for policy in policies]:
            raise CertificateValidationError("Required certificate policy OID missing")

    def _validate_chain(self, certificate: x509.Certificate) -> None:
        trust_anchors = _load_ca_bundle(self.ca_bundle_path)
        if not trust_anchors:
            raise CertificateValidationError("CA bundle is empty")

        for anchor in trust_anchors:
            if anchor.subject != certificate.issuer:
                continue
            if _verify_certificate_signature(certificate, anchor):
                return

        for anchor in trust_anchors:
            if anchor.fingerprint(certificate.signature_hash_algorithm) == certificate.fingerprint(
                certificate.signature_hash_algorithm
            ):
                return

        raise CertificateValidationError("Certificate chain validation failed")


def _load_ca_bundle(path: str) -> list[x509.Certificate]:
    bundle_path = Path(path)
    if not bundle_path.exists():
        raise CertificateValidationError(f"CA bundle not found: {bundle_path}")

    data = bundle_path.read_text(encoding="utf-8")
    blocks = data.split("-----END CERTIFICATE-----")
    certificates: list[x509.Certificate] = []

    for block in blocks:
        if "-----BEGIN CERTIFICATE-----" not in block:
            continue
        pem = (block + "-----END CERTIFICATE-----").encode("utf-8")
        certificates.append(x509.load_pem_x509_certificate(pem))

    return certificates


def _verify_certificate_signature(certificate: x509.Certificate, issuer_certificate: x509.Certificate) -> bool:
    public_key = issuer_certificate.public_key()

    try:
        if hasattr(public_key, "verify"):
            if isinstance(public_key, ec.EllipticCurvePublicKey):
                public_key.verify(
                    certificate.signature,
                    certificate.tbs_certificate_bytes,
                    ec.ECDSA(certificate.signature_hash_algorithm),
                )
            else:
                public_key.verify(
                    certificate.signature,
                    certificate.tbs_certificate_bytes,
                    padding.PKCS1v15(),
                    certificate.signature_hash_algorithm,
                )
            return True
    except Exception:
        return False
    return False
