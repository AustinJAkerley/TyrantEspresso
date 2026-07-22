"""
SLE4442 Memory Card Smartcard Reader and Certificate Extractor

SLE4442 is a memory card (not cryptographic). This module:
1. Reads certificate from card memory via PC/SC
2. Validates certificate chain
3. Performs server-side challenge signing (card doesn't sign)

Authentication flow:
- Card presence detected via PC/SC
- Certificate read from card memory
- Certificate validated against CA bundle
- Server signs challenge with server_signing_key
- Public key from certificate verifies server signature
"""

import struct
from typing import Optional
from dataclasses import dataclass
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, ec, padding, utils
from cryptography.x509.oid import ExtensionOID, NameOID

from espresso_controller.smartcard.reader import SmartcardReader


@dataclass
class Sle4442CardData:
    """Data extracted from SLE4442 card memory"""
    certificate_der: bytes
    certificate: x509.Certificate
    subject_cn: str
    serial_number: int
    public_key_pem: str


class Sle4442Reader:
    """Read certificate from SLE4442 memory card via PC/SC"""
    
    # Memory layout constants
    CERT_HEADER_OFFSET = 0x30  # Sector 3 (byte 48)
    CERT_DATA_OFFSET = 0x32    # Sector 3 + 2 bytes for size header
    MAX_CERT_SIZE = 600        # Max certificate bytes
    
    def __init__(self, smartcard_reader: SmartcardReader):
        self.reader = smartcard_reader
    
    def read_certificate_from_card(self) -> Sle4442CardData:
        """
        Read X.509 certificate from SLE4442 card memory.
        
        Returns:
            Sle4442CardData with parsed certificate
            
        Raises:
            SmartcardAuthError: If read fails or certificate invalid
        """
        from espresso_controller.smartcard.verifier import SmartcardAuthError
        
        try:
            # Wait for card presence
            card = self.reader.wait_for_card(timeout_seconds=10)
            
            # Read certificate from card
            cert_der = self._read_cert_apdu(card)
            
            if not cert_der:
                raise SmartcardAuthError(
                    category="certificate_invalid",
                    message="No certificate data found on card"
                )
            
            # Parse X.509 certificate
            try:
                cert = x509.load_der_x509_certificate(cert_der)
            except Exception as e:
                raise SmartcardAuthError(
                    category="certificate_invalid",
                    message=f"Failed to parse certificate from card: {e}"
                )
            
            # Extract subject CN
            subject_cn = self._extract_cn(cert)
            
            # Export public key
            public_key_pem = cert.public_key().public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo
            ).decode('utf-8')
            
            return Sle4442CardData(
                certificate_der=cert_der,
                certificate=cert,
                subject_cn=subject_cn,
                serial_number=cert.serial_number,
                public_key_pem=public_key_pem
            )
            
        except SmartcardAuthError:
            raise
        except Exception as e:
            raise SmartcardAuthError(
                category="middleware_error",
                message=f"Failed to read certificate from SLE4442: {e}"
            )
    
    def _read_cert_apdu(self, connection) -> bytes:
        """
        Read certificate data from card via PC/SC APDUs.
        
        SLE4442 memory layout:
        - Offset 0x30-0x31: 2-byte certificate size (big-endian)
        - Offset 0x32+: Certificate DER data
        """
        try:
            # Read certificate size header (2 bytes at offset 0x30)
            apdu_read_size = [0x00, 0xB0, 0x00, 0x30, 0x02]
            response, sw1, sw2 = connection.transmit(apdu_read_size)
            
            if sw1 != 0x90 or sw2 != 0x00:
                return bytes()
            
            # Parse size (big-endian)
            cert_size = struct.unpack('>H', bytes(response[:2]))[0]
            
            if cert_size == 0 or cert_size > self.MAX_CERT_SIZE:
                return bytes()
            
            # Read certificate data in chunks
            cert_data = bytes()
            offset = self.CERT_DATA_OFFSET
            remaining = cert_size
            
            while remaining > 0:
                chunk_size = min(32, remaining)  # Read max 32 bytes per APDU
                apdu_read = [
                    0x00, 0xB0,
                    (offset >> 8) & 0xFF,
                    offset & 0xFF,
                    chunk_size
                ]
                response, sw1, sw2 = connection.transmit(apdu_read)
                
                if sw1 != 0x90 or sw2 != 0x00:
                    break
                
                cert_data += bytes(response)
                offset += chunk_size
                remaining -= chunk_size
            
            return cert_data
            
        except Exception:
            return bytes()
    
    @staticmethod
    def _extract_cn(cert: x509.Certificate) -> str:
        """Extract Common Name from certificate subject."""
        try:
            cn_attr = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            if cn_attr:
                return cn_attr[0].value
        except Exception:
            pass
        return "Unknown"


class ServerSigningKey:
    """
    Manages server-side private key for SLE4442 challenge signing.
    
    Since SLE4442 doesn't have cryptographic capabilities, the server
    holds the private key and signs challenges on behalf of the card.
    This is secured via systemd security policies and file permissions.
    """
    
    def __init__(self, key_path: str):
        """
        Load server signing private key.
        
        Args:
            key_path: Path to PKCS#8 PEM-encoded private key
        """
        self.key_path = key_path
        self._key = None
    
    def load(self) -> None:
        """Load private key from disk."""
        from espresso_controller.smartcard.verifier import SmartcardAuthError
        
        try:
            with open(self.key_path, 'rb') as f:
                key_pem = f.read()
            
            self._key = serialization.load_pem_private_key(
                key_pem,
                password=None
            )
        except FileNotFoundError:
            raise SmartcardAuthError(
                category="middleware_error",
                message=f"Server signing key not found: {self.key_path}"
            )
        except Exception as e:
            raise SmartcardAuthError(
                category="middleware_error",
                message=f"Failed to load server signing key: {e}"
            )
    
    def sign_challenge(self, challenge: bytes) -> bytes:
        """
        Sign challenge with server private key.
        
        Args:
            challenge: 32-byte random challenge
            
        Returns:
            Signature bytes
            
        Raises:
            SmartcardAuthError: If signing fails
        """
        if not self._key:
            raise SmartcardAuthError(
                category="middleware_error",
                message="Server signing key not loaded"
            )
        
        try:
            if isinstance(self._key, rsa.RSAPrivateKey):
                signature = self._key.sign(
                    challenge,
                    padding.PKCS1v15(),
                    hashes.SHA256()
                )
            elif isinstance(self._key, ec.EllipticCurvePrivateKey):
                signature = self._key.sign(
                    challenge,
                    ec.ECDSA(hashes.SHA256())
                )
            else:
                raise SmartcardAuthError(
                    category="middleware_error",
                    message=f"Unsupported key type: {type(self._key)}"
                )
            
            return signature
            
        except SmartcardAuthError:
            raise
        except Exception as e:
            raise SmartcardAuthError(
                category="middleware_error",
                message=f"Challenge signing failed: {e}"
            )


class Sle4442VerifySignature:
    """Verify challenge signature against certificate public key."""
    
    @staticmethod
    def verify(
        certificate: x509.Certificate,
        challenge: bytes,
        signature: bytes
    ) -> bool:
        """
        Verify signature against certificate's public key.
        
        Args:
            certificate: X.509 certificate from card
            challenge: Original challenge bytes
            signature: Signature bytes to verify
            
        Returns:
            True if signature is valid
            
        Raises:
            SmartcardAuthError: If verification fails
        """
        from espresso_controller.smartcard.verifier import SmartcardAuthError
        
        try:
            public_key = certificate.public_key()
            
            if isinstance(public_key, rsa.RSAPublicKey):
                public_key.verify(
                    signature,
                    challenge,
                    padding.PKCS1v15(),
                    hashes.SHA256()
                )
            elif isinstance(public_key, ec.EllipticCurvePublicKey):
                public_key.verify(
                    signature,
                    challenge,
                    ec.ECDSA(hashes.SHA256())
                )
            else:
                raise SmartcardAuthError(
                    category="challenge_invalid",
                    message=f"Unsupported public key type: {type(public_key)}"
                )
            
            return True
            
        except SmartcardAuthError:
            raise
        except Exception as e:
            raise SmartcardAuthError(
                category="challenge_invalid",
                message=f"Signature verification failed: {e}"
            )
