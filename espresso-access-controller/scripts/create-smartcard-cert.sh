#!/usr/bin/env bash
set -euo pipefail

# Create a smartcard client certificate using Step-CA
# Usage: create-smartcard-cert.sh <subject-cn> [output.pem] [duration]

CN="${1:-test-user}"
OUTPUT="${2:-${CN}-cert.pem}"
DURATION="${3:-8760h}"
STEP_CA="${STEP_CA_URL:-http://127.0.0.1:9000}"
PROVISIONER="${PROVISIONER_NAME:-admin}"

echo "Creating smartcard certificate for: $CN"
echo "Duration: $DURATION"
echo "CA: $STEP_CA"
echo ""

# Request certificate with client authentication EKU
step ca certificate \
  --ca-url "$STEP_CA" \
  --provisioner "$PROVISIONER" \
  --san "$CN" \
  --not-after "$DURATION" \
  --insecure \
  "$CN" \
  "$OUTPUT"

echo ""
echo "Certificate created: $OUTPUT"
echo "CN: $CN"
echo "Duration: $DURATION"
echo ""
echo "To verify:"
echo "  openssl x509 -in $OUTPUT -text -noout"
