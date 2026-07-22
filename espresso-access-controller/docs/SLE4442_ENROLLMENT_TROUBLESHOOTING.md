# SLE4442 Card Enrollment Troubleshooting

## What We Discovered

✅ **Card Detection:** Working
- Reader: HID Global OMNIKEY 3x21 
- Card ATR: 3B 04 A2 13 10 91 (valid SLE4442)
- PC/SC daemon: Running

❌ **Direct Memory Write:** Blocked
- SLE4442 has security protections preventing direct APDU writes
- Standard ISO/IEC 7816-3 read/write commands blocked
- Likely requires: PIN authentication, card initialization, or vendor middleware

## Root Causes

### 1. **Card Security State**
SLE4442 cards come in various security states:
- **Uninitialized** - Needs activation/PIN setup
- **Locked** - Requires PIN verification before writes
- **Write-protected** - Sectors are read-only

Your card appears to be in a **locked/protected state**.

### 2. **Missing Card Initialization**
Gialer SLE4442 cards may require:
- Initial PIN setup
- Sector initialization
- ACL (Access Control List) configuration

## Solutions

### Option A: Use Card Writer Software (Recommended for SLE4442)

SLE4442 cards are typically programmed with **vendor-specific card writer tools**, not generic APDU commands:

1. **CardPersonalization Tools** (vendor-specific)
   - Gialer provides Windows/Linux tools
   - More reliable than raw APDU approach
   - Contact: support@gialer.com

2. **Card Writer Devices**
   - Some USB card writers support SLE4442
   - Example: Omnikey CardMan tools

### Option B: Use OpenSC with SCard Interface

Try alternative OpenSC approach:

```bash
# List cards recognized by OpenSC
opensc-tool -l

# Try generic card operations
pkcs15-tool --list-public-keys
```

### Option C: Raw APDU with PIN Authentication

If your card has a known PIN:

```bash
# Verify PIN (try common defaults)
python3 -c "
import smartcard
readers = smartcard.System.readers()
connection = readers[0].createConnection()
connection.connect()

# Try PIN: 0000
apdu = [0x00, 0x20, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00, 0x00]
resp, sw1, sw2 = connection.transmit(apdu)
print(f'PIN verify: {sw1:02X} {sw2:02X}')

# If 90 00: PIN correct, try write
if sw1 == 0x90:
    print('PIN verified! Now try enrollment...')
"
```

## PIN Testing Results

**Tested Pins (2026-07-16):**
- 000000 (all zeros)
- 00000000 (4 bytes)
- FFFFFF (all ones)
- 123456 (sequential)
- 000102 (hex sequential)

**Result:** All tests return `0x00 0x20` response
- This non-standard response suggests card doesn't recognize VERIFY command
- Card may require different initialization sequence or vendor middleware
- **Recommendation:** Contact Gialer support for card unlock procedure

## Contacting Gialer Support

For card initialization, PIN recovery, or vendor-specific unlock procedures:

**Email:**
- info@gialer.com
- amz@smacarte.com

**Phone/WhatsApp:**
- +86 138-2376-1799

**When contacting:**
- Mention ATR: `3B 04 A2 13 10 91`
- Ask for: Default PIN, initialization procedure, or vendor card writer tool compatibility
- Reference: SLE4442 memory card purchased from Gialer

### Option D: Replace with Standard Smartcard

For seamless integration, use **PKCS#11 compatible cards**:
- Java Card NXP JCOP
- Thales Luna
- Any card with OpenSC driver support

Benefits:
- Full APDU compliance
- Hardware key generation
- Better PC/SC integration
- Supported by our PKCS#11 verifier

## What We Have Ready

✅ **Certificate Generated:**
- Path: `/tmp/alice-cert.pem` (1923 bytes)
- Subject: CN=alice@espresso
- Valid: 2026-07-16 to 2027-07-16
- Size on card: 1380 bytes (DER)
- Ready once card is unlocked

✅ **Enrollment Script Ready:**
- `/home/auakerley/Projects/TyrantEspresso/espresso-access-controller/scripts/enroll-sle4442.sh`
- Will write cert once card security is bypassed

✅ **Inspection Tools Ready:**
- `scripts/inspect-smartcard.py` - reads cert from card
- Web inspector on port 8888

## Next Steps

1. **Immediate:** Verify card PIN
   ```bash
   python3 -c "
   import smartcard
   readers = smartcard.System.readers()
   conn = readers[0].createConnection()
   conn.connect()
   
   # Try different PINs
   for pin in ['0000', '0123456789ABCDEF', '12345678']:
       apdu = [0x00, 0x20, 0x00, 0x00, len(pin)//2] + list(bytes.fromhex(pin))
       r, s1, s2 = conn.transmit(apdu)
       print(f'{pin}: {s1:02X} {s2:02X}')
   "
   ```

2. **If PIN fails:** Contact card vendor for initialization tools

3. **Alternative:** Switch to PKCS#11 card (immediate success with our system)

4. **Document:** Include findings in card procurement requirements

## System Status

- ✅ Controller ready for SLE4442 mode (`mode = "sle4442"`)
- ✅ Admin API functional for certificate issuance
- ✅ Inspection tools working
- ✅ Enrollment script ready
- ⏳ Waiting on: Card security unlock

## References

- [SLE4442 Datasheet](https://www.smartcardfocus.com/shop/index.php?p=product&id=149)
- [PC/SC Standards](https://en.wikipedia.org/wiki/PC/SC)
- [OpenSC Project](https://github.com/OpenSC/OpenSC)
- [Gialer Support](https://www.gialer.com/)
