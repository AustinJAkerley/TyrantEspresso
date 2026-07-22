#!/usr/bin/env bash
set -euo pipefail

# Initialize Step-CA for Espresso Controller
# Creates root and intermediate CAs, sets up provisioners

STEP_PATH="${1:-/etc/step-ca}"
CA_NAME="${2:-Espresso Access CA}"
ORG="${3:-Tyrant Espresso}"

echo "Initializing Step-CA at $STEP_PATH"

mkdir -p "$STEP_PATH/"{certs,secrets,db}
cd "$STEP_PATH"

# Create root CA
step certificate create \
  --profile root-ca \
  --not-after 87600h \
  --force \
  "$CA_NAME Root" \
  certs/root_ca.crt secrets/root_ca_key

# Create intermediate CA
step certificate create \
  --profile intermediate-ca \
  --ca certs/root_ca.crt \
  --ca-key secrets/root_ca_key \
  --not-after 43800h \
  --force \
  "$CA_NAME Intermediate" \
  certs/intermediate_ca.crt secrets/intermediate_ca_key

echo ""
echo "=== Step-CA Initialization Complete ==="
echo "Root CA: $STEP_PATH/certs/root_ca.crt"
echo "Intermediate CA: $STEP_PATH/certs/intermediate_ca.crt"
echo ""
echo "Next steps:"
echo "1. Copy root CA to espresso controller config:"
echo "   sudo cp $STEP_PATH/certs/root_ca.crt /etc/espresso-controller/trusted-ca.pem"
echo "2. Start Step-CA service:"
echo "   sudo systemctl start step-ca"
echo "3. Create smartcard provisioner:"
echo "   sudo /opt/espresso-access-controller/scripts/create-smartcard-cert.sh"
