# Espresso Access Controller

Raspberry Pi-based, smartcard-controlled power control for an espresso machine and grinder, with integrated Step-CA for certificate management.

## Electrical Safety (Read First)

The Raspberry Pi GPIO must only control a low-voltage, optically isolated input. The espresso machine and grinder must be switched using a properly enclosed relay, contactor, or certified power-control device rated for the equipment's voltage, current, startup surge, and inductive load characteristics. Do not place exposed mains wiring on a breadboard or directly inside the Raspberry Pi electronics compartment.

## Architecture

This system consists of two integrated components running on the same Raspberry Pi:

1. **Espresso Access Controller** — FastAPI service handling smartcard authentication and power relay control
2. **Step-CA** — Local certificate authority issuing and managing smartcard client certificates

Both services are hardened, systemd-managed, and configured to work together seamlessly.

## Features

- Smartcard authentication with certificate and challenge verification
- Override button path for emergency/manual access
- Fail-closed relay control (OFF on startup/shutdown/errors)
- FastAPI local touchscreen API/UI
- Session timing based on `time.monotonic()`
- Fake hardware/smartcard modes for Linux development

## Repository Layout

```text
espresso-access-controller/
├── README.md
├── pyproject.toml
├── config.example.toml
├── src/espresso_controller/
├── tests/
└── systemd/espresso-controller.service
```

## Raspberry Pi OS Setup

1. Install system packages:

```bash
sudo apt update
sudo apt install -y python3 python3-venv pcscd pcsc-tools libpcsclite-dev opensc
```

2. Enable and start PC/SC service:

```bash
sudo systemctl enable --now pcscd
```

3. Create service account and directories:

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin espressoctl
sudo mkdir -p /opt/espresso-access-controller /etc/espresso-controller /var/log/espresso-controller
sudo chown -R espressoctl:espressoctl /opt/espresso-access-controller /var/log/espresso-controller
```

4. Add GPIO and USB reader access groups:

```bash
sudo usermod -aG gpio,plugdev espressoctl
```

## Python Environment Setup

```bash
cd /opt/espresso-access-controller
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e .[dev]
```

## PC/SC Installation and Reader Checks

1. Install PC/SC tools and smartcard utilities:

```bash
sudo apt install -y pcscd pcsc-tools libpcsclite-dev opensc
```

2. Check PC/SC daemon:

```bash
sudo systemctl status pcscd
```

3. Confirm reader visibility:

```bash
pcsc_scan
```

For HID Omnikey readers, ensure the reader appears in `pcsc_scan` output.

4. Install smartcard inspection tools (optional, recommended for SLE4442):

**VSec** (primary tool for SLE4442):
```bash
# VSec may not be in standard repos; try:
sudo apt install -y vsec

# If not found, build from source:
git clone https://github.com/LudovicRousseau/vsec.git
cd vsec && make && sudo make install
```

**Cardpeek** (GUI alternative):
```bash
sudo apt install -y cardpeek cardpeek-data
# Launch: cardpeek
```

**LibChipcard** (low-level inspection):
```bash
sudo apt install -y libchipcard-tools
```

**Scriptor** (APDU scripting, likely already installed):
```bash
scriptor -h  # Test if available
```

These tools provide: memory dumps, sector locking status, PIN management, card diagnostics, and APDU scripting.

## Smartcard Modes: PKCS#11 vs SLE4442

This controller supports two smartcard authentication modes:

### PKCS#11 Mode (Cryptographic Cards)

For cards with hardware-backed key generation and signing (e.g., Java Card, cryptographic tokens):

- Private key generation: **on card** (key never leaves)
- Challenge signing: **on card** (most secure)
- Configuration: `smartcard.mode = "pkcs11"`
- Requires: PKCS#11 middleware module

```toml
[smartcard]
mode = "pkcs11"
pkcs11_module = "/usr/lib/opensc-pkcs11.so"
token_label = "AUTH TOKEN"
certificate_label = "AUTH CERT"
private_key_label = "AUTH KEY"
```

### SLE4442 Mode (Memory Cards)

For memory cards (e.g., Gialer SLE4442) that store certificates but don't support cryptography:

- Certificate storage: **on card** (read-only memory)
- Private key: **on server** (secured by systemd/file permissions)
- Challenge signing: **on server** (server signs with stored key)
- Configuration: `smartcard.mode = "sle4442"`
- Requires: Server signing key file

```toml
[smartcard]
mode = "sle4442"
server_signing_key = "/etc/espresso-controller/server_signing_key.pem"
```

**SLE4442 Advantages:**
- Works with low-cost memory cards
- No PKCS#11 middleware required
- No card-specific signing mechanism tuning

**SLE4442 Trade-off:**
- Private key stored on server (vs hardware-backed)
- Signing happens server-side (vs on card)
- Still provides certificate + public key on card for identity verification

**Setup for SLE4442:**

1. Generate server signing key:

```bash
openssl genrsa -out server_signing_key.pem 4096
sudo install -m 600 -o espressoctl server_signing_key.pem /etc/espresso-controller/
```

2. Issue certificates via Step-CA:

```bash
curl -X POST http://127.0.0.1:8080/api/admin/certificates/issue \
  -H "Authorization: Bearer admin-token" \
  -H "Content-Type: application/json" \
  -d '{"common_name": "alice", "duration_hours": 8760}'
```

3. Enroll certificate onto card:

```bash
./scripts/enroll-sle4442.sh alice-cert.pem alice-ca.pem
```

4. Read certificate from card (verify):

```bash
./scripts/read-sle4442.sh
```

For detailed SLE4442 setup and integration, see [SMARTCARD_SLE4442_GUIDE.md](docs/SMARTCARD_SLE4442_GUIDE.md).

## Smartcard Inspection & Validation Tools

Multiple tools available for validating smartcard state and contents:

### VSec (Recommended for Memory Cards)

Deep smartcard inspection tool for SLE4442 and similar memory cards:

```bash
# Get card info (ATR, memory size, security status)
vsec -c

# Dump full card memory to binary file
vsec -r card-dump.bin

# View memory hexdump
hexdump -C card-dump.bin | head -50

# Generate diagnostic report
vsec -D report.txt
```

**For detailed VSec usage**, see [VSEC_INTEGRATION.md](docs/VSEC_INTEGRATION.md).

### Python Inspection Scripts

**Terminal-based inspector:**
```bash
python3 scripts/inspect-smartcard.py
```

**Web-based inspector (browser UI):**
```bash
python3 scripts/smartcard-web.py
# Then open: http://localhost:8888
```

### Admin API Endpoint

**Get card info via REST API:**
```bash
curl -X GET http://127.0.0.1:8080/api/admin/smartcard/info \
  -H "Authorization: Bearer admin-token"
```

Returns JSON with card details: ATR, type, memory size, readability status.

### Verification Workflow

After certificate enrollment, verify with VSec:

```bash
# 1. Check before enrollment
vsec -c

# 2. Enroll certificate
./scripts/enroll-sle4442.sh cert.pem ca.pem

# 3. Verify after enrollment
vsec -r card-dump.bin
hexdump -C card-dump.bin | grep -A 5 "30 81"  # Look for DER SEQUENCE marker (cert)

# 4. Read certificate via controller
python3 scripts/inspect-smartcard.py
```

## Find Required PKCS#11 Middleware

Typical locations:

- `/usr/lib/opensc-pkcs11.so`
- `/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so`
- Vendor-provided `.so` for your card

Use:

```bash
find /usr/lib -name '*pkcs11*.so' 2>/dev/null
```

Update `smartcard.pkcs11_module` in config.

## Configuration

Copy and edit:

```bash
sudo cp config.example.toml /etc/espresso-controller/config.toml
sudo chown root:root /etc/espresso-controller/config.toml
sudo chmod 640 /etc/espresso-controller/config.toml
```

The controller validates security-sensitive fields at startup and fails closed if they are missing.

## Local Development (Fake Hardware)

Run without GPIO/smartcard hardware:

```bash
cd espresso-access-controller
python -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
python -m espresso_controller.main --config config.example.toml --fake-hardware
```

Set `smartcard.use_fake = true` in config for fake smartcard auth.

## Run Tests

```bash
cd espresso-access-controller
source .venv/bin/activate
pytest
```

## Systemd Install

```bash
sudo cp systemd/espresso-controller.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now espresso-controller.service
sudo systemctl status espresso-controller.service
```

## Chromium Kiosk Mode

Create an autostart entry (desktop user session):

```bash
chromium-browser --kiosk --incognito --disable-pinch --overscroll-history-navigation=0 http://127.0.0.1:8080/
```

## GPIO Pin Connections

- Relay control pin: `relay.gpio_pin` (default BCM 17)
- Override button pin: `override_button.gpio_pin` (default BCM 27)

Use BCM numbering consistently.

## Relay Active-High vs Active-Low

- `active_high = true`: GPIO high turns relay ON.
- `active_high = false`: GPIO low turns relay ON.

Choose based on relay board input behavior and verify with a multimeter before connecting loads.

## Troubleshooting

**Relay Issues:**
- Relay never turns on: verify `active_high` and GPIO wiring.
- Test with multimeter before connecting loads.

**Smartcard Detection:**
- Reader not detected: verify `pcscd` is running (`sudo systemctl status pcscd`)
- Use `pcsc_scan` to check for reader
- Use `vsec -c` for VSec diagnostics

**Smartcard Authentication:**
- Auth fails: verify certificate on card with `python3 scripts/inspect-smartcard.py`
- Dump memory with `vsec -r card-dump.bin` to inspect raw certificate
- Check EKU and policy OID settings in config

**PKCS#11 Mode:**
- Challenge signing fails: check token/key labels and middleware mechanism support
- Verify module with `find /usr/lib -name '*pkcs11*.so'`

**Certificate Enrollment (SLE4442):**
- See [SLE4442_ENROLLMENT_TROUBLESHOOTING.md](docs/SLE4442_ENROLLMENT_TROUBLESHOOTING.md) for PIN/security issues
- Use VSec to verify card state before and after enrollment

**Permission Issues:**
- Service cannot access GPIO/reader: check `SupplementaryGroups`, udev rules, and permissions
- User `espressoctl` needs: `gpio`, `plugdev` groups

## Card-Specific Integration Notes

Smartcard middleware differs by card. This project implements the card-independent logic (certificate validation, EKU/policy checks, challenge generation, signature verification) and a PKCS#11 adapter boundary. You may need to tune token labels, key labels, and signing mechanisms for your specific card/middleware combination.

Use VSec to validate card state and contents throughout the lifecycle:
- Pre-enrollment: Confirm card is blank/ready
- Post-enrollment: Verify certificate was written correctly
- Diagnostics: Inspect memory, sectors, and security settings

## Smartcard Tools Reference

For details on available tools, installation, and SLE4442 card minting requirements, see [SMARTCARD_TOOLS_INVENTORY.md](docs/SMARTCARD_TOOLS_INVENTORY.md).

This document includes:
- Current tools inventory (what's installed)
- Missing tools for SLE4442 initialization
- Workflow limitations and recommendations
- Contact information for vendor support
