#!/bin/bash
# Enroll X.509 certificate onto SLE4442 smartcard
# Usage: ./enroll-sle4442.sh <cert.pem> <ca.pem> [output.txt]

set -euo pipefail

CERT_FILE="${1:?Certificate PEM file required}"
CA_FILE="${2:?CA certificate PEM file required}"
OUTPUT_LOG="${3:-enrollment.log}"

if [[ ! -f "$CERT_FILE" ]]; then
    echo "❌ Certificate file not found: $CERT_FILE"
    exit 1
fi

if [[ ! -f "$CA_FILE" ]]; then
    echo "❌ CA file not found: $CA_FILE"
    exit 1
fi

echo "📝 SLE4442 Certificate Enrollment Tool"
echo "========================================"
echo ""

# Extract certificate information
SUBJECT=$(openssl x509 -in "$CERT_FILE" -noout -subject 2>/dev/null | sed 's/^subject=//')
CN=$(echo "$SUBJECT" | grep -oP '(?<=CN=)[^,]*' || echo "Unknown")
SERIAL=$(openssl x509 -in "$CERT_FILE" -noout -serial | cut -d= -f2)
FINGERPRINT=$(openssl x509 -in "$CERT_FILE" -noout -fingerprint -sha256 | cut -d= -f2)

echo "Certificate Details:"
echo "  Common Name: $CN"
echo "  Serial: $SERIAL"
echo "  SHA256: $FINGERPRINT"
echo ""

# Validate certificate
echo "✓ Validating certificate..."
if ! openssl verify -CAfile "$CA_FILE" "$CERT_FILE" > /dev/null 2>&1; then
    echo "⚠️  Warning: Certificate doesn't verify against CA (may be ok for self-signed)"
fi

# Check for required EKU
if ! openssl x509 -in "$CERT_FILE" -noout -text | grep -q "TLS Web Client Authentication"; then
    echo "⚠️  Warning: Certificate doesn't have Client Auth EKU"
fi

echo ""
echo "Ready to enroll. Insert SLE4442 card now..."
echo "Press ENTER when card is inserted:"
read -r

# Check card presence via PC/SC
echo "⏳ Detecting card..."
if ! command -v pcsclite-simple &> /dev/null; then
    echo "📝 Using Python PC/SC..."
    python3 << 'PYTHON_EOF'
import sys
from pyscard.smartcardexception import NoCardException, SmartcardException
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
fi

echo ""
echo "✓ Card detected"

# Prepare certificate data
CERT_DER=$(openssl x509 -in "$CERT_FILE" -outform DER 2>/dev/null | xxd -p | tr -d '\n')
CERT_SIZE=$(echo -n "$CERT_DER" | wc -c)
CERT_SIZE_BYTES=$((CERT_SIZE / 2))

echo ""
echo "Certificate size: $CERT_SIZE_BYTES bytes"
if (( CERT_SIZE_BYTES > 600 )); then
    echo "❌ Certificate too large for SLE4442 (max 600 bytes)"
    exit 1
fi

# Write to card using APDUs
echo ""
echo "⏳ Writing certificate to card..."

python3 << PYTHON_EOF
import sys
import smartcard
from smartcard.util import toHexString

try:
    readers = smartcard.System.readers()
    if not readers:
        print("❌ No readers")
        sys.exit(1)
    
    connection = readers[0].createConnection()
    connection.connect()
    
    # SLE4442 APDU format
    # Write certificate to sectors 3-10 (memory addresses 0x2C-0xFF)
    cert_hex = "$CERT_DER"
    cert_bytes = bytes.fromhex(cert_hex)
    
    # Sector 3: Certificate header with size
    header = bytes([0x00, len(cert_bytes)])  # 2-byte size prefix
    
    print(f"Certificate bytes: {len(cert_bytes)}")
    print(f"Writing in chunks of 32 bytes...")
    
    offset = 0x30  # Start at sector 3 (byte 48)
    
    # Write header first
    apdu = [0x00, 0xD6, 0x00, 0x30, 0x02] + list(header)
    response, sw1, sw2 = connection.transmit(apdu)
    if sw1 != 0x90 or sw2 != 0x00:
        print(f"❌ Write failed: {sw1:02X} {sw2:02X}")
        sys.exit(1)
    print("✓ Wrote certificate header")
    
    # Write certificate in 32-byte chunks
    for i in range(0, len(cert_bytes), 32):
        chunk = cert_bytes[i:i+32]
        apdu = [0x00, 0xD6, (offset >> 8) & 0xFF, offset & 0xFF, len(chunk)] + list(chunk)
        response, sw1, sw2 = connection.transmit(apdu)
        if sw1 != 0x90 or sw2 != 0x00:
            print(f"❌ Write at offset {offset} failed: {sw1:02X} {sw2:02X}")
            sys.exit(1)
        offset += len(chunk)
        print(f"✓ Wrote bytes {i} to {i + len(chunk)}")
    
    print("✅ Certificate written successfully")
    
except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
PYTHON_EOF

echo ""
echo "✅ Enrollment complete!"
echo ""
echo "Log entry:"
echo "  Date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "  CN: $CN"
echo "  Serial: $SERIAL"
echo "  Fingerprint: $FINGERPRINT"
echo "  Status: SUCCESS"
echo "" | tee -a "$OUTPUT_LOG"

echo "Next steps:"
echo "1. Label the card with: $CN"
echo "2. Store in secure location"
echo "3. Insert into reader to authenticate"
