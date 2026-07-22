#!/bin/bash
# Read certificate from SLE4442 smartcard and display details
# Usage: ./read-sle4442.sh [output.pem]

set -euo pipefail

OUTPUT_FILE="${1:-certificate.pem}"

echo "📖 SLE4442 Certificate Reader"
echo "============================="
echo ""

echo "⏳ Detecting card..."
python3 << 'PYTHON_EOF'
import sys
from pyscard.smartcardexception import NoCardException
import smartcard
try:
    readers = smartcard.System.readers()
    if not readers:
        print("❌ No PC/SC readers found")
        sys.exit(1)
    reader = readers[0]
    print(f"✓ Reader: {reader}")
    connection = reader.createConnection()
    connection.connect()
    print("✓ Card detected")
except NoCardException:
    print("❌ No card detected")
    sys.exit(1)
except Exception as e:
    print(f"❌ Error: {e}")
    sys.exit(1)
PYTHON_EOF

echo ""
echo "⏳ Reading certificate from card..."

python3 << PYTHON_EOF
import sys
import struct
from cryptography import x509
from cryptography.hazmat.backends import default_backend
import smartcard

try:
    readers = smartcard.System.readers()
    connection = readers[0].createConnection()
    connection.connect()
    
    # Read certificate size header (2 bytes at offset 0x30)
    apdu_read_size = [0x00, 0xB0, 0x00, 0x30, 0x02]
    response, sw1, sw2 = connection.transmit(apdu_read_size)
    
    if sw1 != 0x90 or sw2 != 0x00:
        print("❌ Failed to read certificate header")
        sys.exit(1)
    
    # Parse size (big-endian)
    cert_size = struct.unpack('>H', bytes(response[:2]))[0]
    print(f"Certificate size: {cert_size} bytes")
    
    if cert_size == 0 or cert_size > 600:
        print("❌ Invalid certificate size")
        sys.exit(1)
    
    # Read certificate data
    cert_data = bytes()
    offset = 0x32
    remaining = cert_size
    
    while remaining > 0:
        chunk_size = min(32, remaining)
        apdu_read = [0x00, 0xB0, (offset >> 8) & 0xFF, offset & 0xFF, chunk_size]
        response, sw1, sw2 = connection.transmit(apdu_read)
        
        if sw1 != 0x90 or sw2 != 0x00:
            break
        
        cert_data += bytes(response)
        offset += chunk_size
        remaining -= chunk_size
    
    if not cert_data:
        print("❌ No certificate data read")
        sys.exit(1)
    
    # Parse certificate
    try:
        cert = x509.load_der_x509_certificate(cert_data, default_backend())
    except Exception as e:
        print(f"❌ Failed to parse certificate: {e}")
        sys.exit(1)
    
    # Extract information
    subject = cert.subject.rfc4514_string()
    issuer = cert.issuer.rfc4514_string()
    serial = hex(cert.serial_number)
    not_before = cert.not_valid_before
    not_after = cert.not_valid_after
    
    print("")
    print("Certificate Details:")
    print(f"  Subject: {subject}")
    print(f"  Issuer: {issuer}")
    print(f"  Serial: {serial}")
    print(f"  Valid from: {not_before}")
    print(f"  Valid until: {not_after}")
    
    # Export as PEM
    cert_pem = "-----BEGIN CERTIFICATE-----\\n"
    import base64
    cert_b64 = base64.b64encode(cert_data).decode('utf-8')
    for i in range(0, len(cert_b64), 64):
        cert_pem += cert_b64[i:i+64] + "\\n"
    cert_pem += "-----END CERTIFICATE-----"
    
    # Write to file
    with open("$OUTPUT_FILE", "w") as f:
        f.write(cert_pem)
    
    print(f"\\n✅ Certificate saved to $OUTPUT_FILE")
    
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
PYTHON_EOF
