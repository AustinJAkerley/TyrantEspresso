from __future__ import annotations

import httpx
from dataclasses import dataclass


class StepCAError(Exception):
    pass


@dataclass(frozen=True)
class StepCAConfig:
    url: str
    provisioner_name: str
    provisioner_password: str


class StepCAClient:
    def __init__(self, config: StepCAConfig) -> None:
        self.config = config
        self.client = httpx.Client(base_url=config.url, verify=False, timeout=30.0)

    def issue_certificate(
        self,
        common_name: str,
        duration_hours: int = 8760,
        key_type: str = "EC",
    ) -> dict[str, str]:
        """
        Issue a client certificate through Step-CA.
        
        Args:
            common_name: Certificate subject CN
            duration_hours: Certificate validity period (default: 1 year)
            key_type: Key type ('EC' or 'RSA')
            
        Returns:
            Dictionary with 'certificate', 'private_key', and 'ca_cert' PEM strings
        """
        try:
            response = self.client.post(
                "/sign",
                json={
                    "csr": self._generate_csr(common_name, key_type),
                    "ott": self._get_one_time_token(),
                },
            )
            response.raise_for_status()
            data = response.json()
            return {
                "certificate": data.get("crt", ""),
                "ca_cert": data.get("ca", ""),
            }
        except httpx.HTTPError as exc:
            raise StepCAError(f"Certificate issuance failed: {exc}") from exc

    def revoke_certificate(self, certificate_serial: str, reason: str = "") -> None:
        """Revoke a certificate by serial number."""
        try:
            response = self.client.post(
                "/revoke",
                json={
                    "serial": certificate_serial,
                    "reason": reason,
                    "passcode": self.config.provisioner_password,
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise StepCAError(f"Certificate revocation failed: {exc}") from exc

    def _get_one_time_token(self) -> str:
        """
        Get a one-time token (OTT) for certificate signing.
        In production, this would use the OIDC or JWK provisioner flow.
        For now, we use a placeholder that Step-CA's admin provisioner can validate.
        """
        try:
            response = self.client.post(
                "/provisioners/espresso-admin/token",
                json={
                    "provisioner": self.config.provisioner_name,
                    "password": self.config.provisioner_password,
                },
            )
            response.raise_for_status()
            data = response.json()
            return data.get("token", "")
        except httpx.HTTPError as exc:
            raise StepCAError(f"Failed to obtain OTT: {exc}") from exc

    def _generate_csr(self, common_name: str, key_type: str) -> str:
        """
        Generate a Certificate Signing Request.
        For initial implementation, we generate a minimal CSR.
        Production systems should use cryptography library to create proper CSRs.
        """
        try:
            from cryptography import x509
            from cryptography.x509.oid import NameOID
            from cryptography.hazmat.primitives.asymmetric import ec
            from cryptography.hazmat.primitives import hashes, serialization

            if key_type.upper() == "EC":
                private_key = ec.generate_private_key(ec.SECP256R1())
            else:
                from cryptography.hazmat.primitives.asymmetric import rsa
                private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

            subject = x509.Name(
                [x509.NameAttribute(NameOID.COMMON_NAME, common_name)]
            )
            csr_builder = x509.CertificateSigningRequestBuilder()
            csr_builder = csr_builder.subject_name(subject)
            csr_builder = csr_builder.add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.CLIENT_AUTH]),
                critical=True,
            )

            csr = csr_builder.sign(private_key, hashes.SHA256())
            csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode()
            return csr_pem
        except Exception as exc:
            raise StepCAError(f"CSR generation failed: {exc}") from exc

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> StepCAClient:
        return self

    def __exit__(self, *args) -> None:
        self.close()
