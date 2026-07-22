# SLE4442 Smartcard Integration Guide

## Overview

This guide covers using **Gialer SLE4442 cards with Omnikey HID readers** on Raspberry Pi for the espresso-access-controller. Since SLE4442 is a memory card (not cryptographic), we use a **hybrid approach**:

- **Card stores**: X.509 certificate + public key (read-only)
- **Server signs**: Challenge-response signatures using server's private key
- **Authentication**: Card presence + certificate validity + challenge signature

This provides **physical card authentication** with **centralized key management** for better security on limited hardware.

---

## Hardware Setup

### Omnikey HID USB Reader

**On Raspberry Pi OS:**

```bash
# Install PC/SC middleware and tools
sudo apt-get update
sudo apt-get install -y pcscd pcsc-tools libpcsclite-dev

# Start PC/SC daemon
sudo systemctl start pcscd
sudo systemctl enable pcscd

# Verify reader detection
pcsc_scan
```

**Expected output when card inserted:**
```
Reader 1: HID Omnikey 3021 USB [HID Omnikey 3021 USB] (12345678)
```

### Verify Card Detection

```bash
# List readers
python3 -c "from pyscard.smartcardexception import *; import smartcard; readers = smartcard.System.readers(); print(f'Readers: {readers}')"

# Run controller tests
cd espresso-access-controller
python3 -m pytest tests/test_smartcard_reader.py -v
```

---

## Certificate Enrollment Workflow

### Step 1: Generate Server Signing Key

The controller uses a **server-side PKCS#8 private key** for all challenge signatures (not card-based):

```bash
# Generate 4096-bit RSA private key
openssl genrsa -out server_signing_key.pem 4096

# Keep this secure - never share or expose via API
# Location on Pi: /etc/espresso-controller/server_signing_key.pem
```

### Step 2: Issue Certificate from Step-CA

Use the admin API to issue a certificate for each smartcard:

```bash
# Via admin endpoint
curl -X POST http://127.0.0.1:8080/api/admin/certificates/issue \
  -H "Authorization: Bearer admin-token" \
  -H "Content-Type: application/json" \
  -d '{
    "common_name": "alice@espresso",
    "duration_hours": 8760,
    "key_type": "rsa"
  }'
```

**Response:**
```json
{
  "certificate": "-----BEGIN CERTIFICATE-----\nMIIDXTCCAkWgAwIBAgIRAL...",
  "ca_cert": "-----BEGIN CERTIFICATE-----\nMIIDbjCCAlagAwIBAgIRAQ..."
}
```

### Step 3: Write Certificate to SLE4442 Card

Use the enrollment script to load certificate onto the card:

```bash
# Enroll certificate onto card
./scripts/enroll-sle4442.sh alice-cert.pem alice-ca.pem

# Input:
# - Card holder name (printed on card): alice
# - Certificate PEM file
# - CA certificate PEM file
```

**What gets written to card:**
- Certificate (max ~600 bytes, compressed format)
- Public key (extracted from certificate, ~290 bytes for RSA)
- Metadata (subject CN, issuer CN, serial number)

**Card memory layout:**
```
Sector 0-2: Reserved (security keys)
Sector 3: Certificate header + metadata
Sector 4-7: Certificate data (chunked across sectors)
Sector 8-10: Public key PEM
Sector 11: Checksum/CRC
```

---

## Authentication Flow (SLE4442 Hybrid Mode)

### 1. Card Detection
```
User inserts SLE4442 → PC/SC reader detects → SmartcardReader.is_card_present() → true
```

### 2. Certificate Reading
```
SmartcardReader reads raw bytes from card memory
Bytes decoded into X.509 certificate PEM
Certificate validated:
  ✓ Valid date range
  ✓ Signed by trusted CA
  ✓ Subject CN matches metadata stored on card
  ✓ Public key matches card-stored key
```

### 3. Challenge-Response
```
Controller generates 32-byte random challenge
Sends to card (card echoes back to prove presence)
Controller signs challenge with SERVER_SIGNING_KEY
Server signature verified using certificate's public key
→ Proof: Card present + cert valid + server confirms it
```

### 4. Session Activation
```
If all checks pass → AuthenticatedIdentity created
Session manager tracks time, relay activated
Override button can terminate session
```

---

## Configuration for SLE4442 Mode

**config.toml:**
```toml
[smartcard]
enabled = true
use_fake = false
mode = "sle4442"                           # NEW: sle4442 | pkcs11
sle4442_cert_label = "ESPRESSO-CERT"       # Label on card
sle4442_key_label = "ESPRESSO-KEY"         # Label on card
ca_bundle = "/etc/espresso-controller/ca-bundle.pem"
required_eku = "1.3.6.1.5.5.7.3.2"         # Client auth EKU
auth_timeout_seconds = 15
server_signing_key = "/etc/espresso-controller/server_signing_key.pem"  # NEW
```

---

## Installation Steps

### On Raspberry Pi

```bash
# 1. Install PC/SC
sudo apt-get install -y pcscd pcsc-tools libpcsclite-dev

# 2. Download enrollment script
sudo curl -o /usr/local/bin/enroll-sle4442.sh \
  https://raw.githubusercontent.com/yourusername/espresso-controller/main/scripts/enroll-sle4442.sh
sudo chmod +x /usr/local/bin/enroll-sle4442.sh

# 3. Generate server signing key
openssl genrsa -out /etc/espresso-controller/server_signing_key.pem 4096
sudo chown espressoctl:espressoctl /etc/espresso-controller/server_signing_key.pem
sudo chmod 600 /etc/espresso-controller/server_signing_key.pem

# 4. Copy CA bundle
sudo cp ca-bundle.pem /etc/espresso-controller/ca-bundle.pem
sudo chown espressoctl:espressoctl /etc/espresso-controller/ca-bundle.pem

# 5. Update config.toml with server_signing_key path

# 6. Restart service
sudo systemctl restart espresso-controller
```

---

## Testing SLE4442 Authentication

```bash
# 1. Start controller with test card in reader
python3 -m espresso_controller.main

# 2. Check status
curl http://localhost:8080/api/status

# Expected: card_present: true

# 3. Authenticate (PIN not used for SLE4442 mode)
curl -X POST http://localhost:8080/api/authenticate \
  -H "Content-Type: application/json" \
  -d '{"pin": "ignored"}'

# Expected: authenticated_subject: "alice@espresso"

# 4. Start session
curl -X POST http://localhost:8080/api/session/start \
  -H "Content-Type: application/json" \
  -d '{"duration_seconds": 300}'

# Expected: power_active: true, remaining_session_seconds: 300
```

---

## Troubleshooting

### Reader Not Detected

```bash
# Check daemon
sudo systemctl status pcscd

# Check USB
lsusb | grep -i omnikey

# Restart daemon
sudo systemctl restart pcscd
```

### Certificate Read Fails

```bash
# Enable debug logging in config.toml
log_level = "DEBUG"

# Check systemd logs
sudo journalctl -u espresso-controller -n 50
```

### Authentication Fails with "invalid_certificate"

```bash
# Verify CA bundle
openssl x509 -in /etc/espresso-controller/ca-bundle.pem -text -noout

# Verify cert on card
./scripts/read-sle4442.sh  # Reads raw certificate from card
```

---

## Security Considerations

✅ **What we secure:**
- Certificate stored on physical card (loss = can't access)
- CA signature validates card authenticity
- Public key on card matches authority

⚠️ **Limitations (inherent to SLE4442):**
- Private key stored on server (could be compromised)
- Challenge signature created server-side (not hardware-backed)
- Card memory not encrypted (readable with card reader)

✅ **Mitigation:**
- Server key in `/etc/espresso-controller/` with restricted permissions (600)
- Only accessible to `espressoctl` user
- Systemd security: `ProtectSystem=full, PrivateTmp`
- Network: Controller only on localhost or internal network
- Use HTTPS in production (TLS termination in front)

---

## Moving to Hardware-Backed Cryptography

When you upgrade to **Java Card with PKCS#11**:

1. Private key generation moves to card (`GmapSmartcardVerifier`)
2. Challenge signing happens on card (secure, exportable key never leaves)
3. Certificate stored in card's secure storage
4. Config changes to: `mode = "pkcs11"` with PKCS#11 module path

All authentication flow logic remains unchanged - only implementation switches from server-signing to card-signing.

---

## References

- [PC/SC Architecture](https://en.wikipedia.org/wiki/PC/SC)
- [SLE4442 Memory Map](https://www.smartcardfocus.com/shop/index.php?p=product&id=149)
- [X.509 Certificate Format](https://en.wikipedia.org/wiki/X.509)
- [OpenSSL CSR Generation](https://www.openssl.org/docs/man1.1.1/man1/req.html)
