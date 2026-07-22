# VSec Smartcard Inspector Integration

VSec is an open-source tool for deep smartcard inspection, particularly useful for memory cards like SLE4442.

## What is VSec?

- **Purpose:** Inspect smartcard structure, memory layout, and data
- **Supported Cards:** Memory cards (SLE4442, SLE4428, etc.), contact-based smartcards
- **License:** Open source
- **Installation:** Available in many Linux distributions

## Installation

### Raspberry Pi OS

```bash
sudo apt-get install -y vsec opensc-tools
```

### Verify Installation

```bash
vsec --version
```

## Using VSec with SLE4442

### 1. Basic Card Info

```bash
vsec -c
```

**Output Example:**
```
Card ATR: 3B 04 A2 13 10 91
Card Type: Gialer SLE4442
Memory Size: 256 bytes
Sectors: 11
```

### 2. Read Memory Layout

```bash
vsec -d
```

Shows detailed memory map with read/write permissions for each sector.

### 3. Dump Card Memory

```bash
vsec -r output.bin
```

Saves complete card memory to binary file (useful for backup/analysis).

### 4. Inspect Specific Sectors

```bash
vsec -s 3 -d
```

Dump sector 3 (certificate storage area for SLE4442).

## VSec Integration via Admin API

Future enhancement: Add admin endpoint to run VSec inspection:

```bash
curl -X GET http://127.0.0.1:8080/api/admin/smartcard/inspect \
  -H "Authorization: Bearer admin-token"
```

This endpoint would:
1. Execute `vsec` command on connected card
2. Parse output
3. Return structured JSON with memory map
4. Show certificate presence and validity
5. Warn if card not initialized

## Workflow: Certificate Enrollment with VSec Verification

### Step 1: Check Card Before Enrollment

```bash
vsec -c
# Verify card is blank/empty
```

### Step 2: Issue Certificate from Step-CA

```bash
curl -X POST http://127.0.0.1:8080/api/admin/certificates/issue \
  -H "Authorization: Bearer admin-token" \
  -d '{"common_name": "alice", "duration_hours": 8760}' > alice.json

CERT=$(jq -r '.certificate' alice.json)
CA_CERT=$(jq -r '.ca_cert' alice.json)
echo "$CERT" > alice-cert.pem
echo "$CA_CERT" > alice-ca.pem
```

### Step 3: Enroll Certificate to Card

```bash
./scripts/enroll-sle4442.sh alice-cert.pem alice-ca.pem
```

### Step 4: Verify Enrollment with VSec

```bash
vsec -r card-dump.bin
hexdump -C card-dump.bin | head -50
```

Should show:
- Sector 3 header with certificate size
- Certificate data (DER-encoded with `30 81` or `30 82` SEQUENCE markers)
- Public key data in later sectors

### Step 5: Verify Card Authentication

```bash
curl -X POST http://127.0.0.1:8080/api/authenticate
# Card should authenticate successfully
```

## Advanced VSec Usage

### PIN Management

```bash
# Change card PIN (if supported by card)
vsec -p <old-pin> -n <new-pin>
```

### Card Protection

```bash
# Lock sectors (make read-only)
vsec -l 3 4 5 6  # Lock sectors 3-6
```

### Diagnostic Report

```bash
vsec -D report.txt
```

Generates comprehensive diagnostic report with memory map, ACL settings, card health.

## VSec vs Controller Admin Endpoint

| Feature | VSec Tool | Admin Endpoint |
|---------|-----------|----------------|
| Deep memory inspection | ✅ Yes | ❌ Limited |
| Card dump/backup | ✅ Yes | ❌ No |
| Sector locking | ✅ Yes | ❌ No |
| PIN management | ✅ Yes | ❌ No |
| Easy integration | ❌ Command-line | ✅ REST API |
| Automation | ⚠️  Hard | ✅ Easy |
| Network access | ❌ Local only | ✅ Remote (with token) |

## Troubleshooting VSec

### VSec command not found

```bash
which vsec
# If not found: sudo apt-get install vsec
```

### Reader not detected by VSec

```bash
# Verify pcscd is running
sudo systemctl status pcscd

# List readers
opensc-tool -l
```

### "Access denied" on card operations

```bash
# Check card security settings
vsec -c -v

# May need PIN authentication
vsec -p <pin> -r output.bin
```

## Security Notes

✅ **VSec is Safe for Inspection:**
- Read-only by default
- Doesn't modify card data
- Runs locally (no network exposure)
- Good for verification after enrollment

⚠️ **When Using in Admin Context:**
- VSec output should be restricted to admin users
- Don't expose raw hex dumps to untrusted parties
- Use HTTPS if making admin requests over network
- Log VSec invocations for audit trail

## Resources

- **VSec Homepage:** https://github.com/opensc/vsec (or installed docs)
- **SLE4442 Datasheet:** https://www.smartcardfocus.com/shop/index.php?p=product&id=149
- **PC/SC Architecture:** https://en.wikipedia.org/wiki/PC/SC
- **OpenSC Tools:** https://github.com/OpenSC/OpenSC

## Next Steps

1. Install VSec: `sudo apt-get install vsec`
2. Test on blank card: `vsec -c`
3. Use admin endpoint to issue certificate
4. Enroll and verify with VSec
5. Authenticate with controller
