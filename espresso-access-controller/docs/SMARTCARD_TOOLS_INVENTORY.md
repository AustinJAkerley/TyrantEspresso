# Smartcard Tools Inventory & Requirements for SLE4442 Minting

## Current Tools Installed ✓

### System-Level Tools
- ✅ **pcscd** - PC/SC daemon (running)
- ✅ **pcscd-tools** - PC/SC utilities (`pcsc_scan`, `scriptor`)
- ✅ **libccid** - CCID reader driver
- ✅ **opensc** - OpenSC utilities (PKCS#11 focused)
- ✅ **scriptor** - APDU command executor
- ✅ **openssl** - Certificate/crypto utilities

### Python Libraries
- ✅ **pyscard** 2.3.1 - smartcard module (PC/SC wrapper)
- ✅ **cryptography** 49.0.0 - X.509, RSA, ECDSA, key generation
- ✅ **PySimpleGUI** - GUI for smartcard inspection
- ✅ **FastAPI** - Web API for smartcard info

### Hardware
- ✅ **HID OMNIKEY 3x21** - USB smartcard reader (detected)
- ✅ **Gialer SLE4442** - Memory card (ATR: 3B 04 A2 13 10 91)

## Missing or Limited Tools

### 1. **VSec** (Priority: HIGH)
**Purpose:** Deep SLE4442 initialization, PIN management, sector locking/unlocking

**What it does:**
```bash
vsec -c          # Get card info
vsec -i          # Initialize card
vsec -p          # Set/change PIN
vsec -u          # Unlock/unblock card
vsec -w          # Write to memory
vsec -r dump.bin # Read full memory
```

**Status:** Not in standard Debian repos
**Solution:** Build from source or contact Gialer for binary

### 2. **Gialer Card Writer Software** (Priority: HIGH)
**Purpose:** Official tool for SLE4442 initialization and provisioning

**Expected features:**
- Card initialization workflow
- Default PIN setup
- Sector configuration
- Certificate enrollment
- Access control lists (ACL) management

**Status:** Not in Debian repos (vendor-specific)
**Solution:** Contact Gialer support at info@gialer.com

### 3. **Cardpeek** (Priority: MEDIUM)
**Purpose:** GUI for reading/inspecting smartcard contents

**Status:** Available in Debian
**Installation:**
```bash
sudo apt install cardpeek cardpeek-data
```

**Use:**
```bash
cardpeek  # Launch GUI
```

### 4. **GPA (GNU Privacy Assistant)** (Priority: MEDIUM)
**Purpose:** OpenPGP/X.509 key management

**Status:** Available in Debian
**Installation:**
```bash
sudo apt install gpa
```

**Use:** GUI for certificate and key management (mainly for OpenPGP cards, not SLE4442)

## Current Workflow Limitations

### What We Can Do ✓
1. **Detect** the card via PC/SC
2. **Read** certificate from card (if already enrolled)
3. **Verify** certificate against CA
4. **Generate** test certificates locally
5. **Inspect** card memory (read-only via Python)
6. **Test** authentication flow (hybrid: card cert + server signing)

### What We Cannot Do ✗
1. **Initialize** the card (security status locked)
2. **Set/unlock** PIN (card doesn't recognize VERIFY APDU)
3. **Write** to protected sectors (6982 security error)
4. **Configure** ACLs or memory protection
5. **Enroll** certificate onto card (write-protected)

## Root Cause: Non-Standard Response Code

All PIN verification attempts return `0x00 0x20`:
- Standard SLE4442 would return `0x63` (wrong PIN) or `0x90 0x00` (verified)
- Our card returns unknown status
- Suggests: Card needs vendor initialization sequence before standard APDU commands work

## Recommended Actions

### Option A: Try Cardpeek (Immediate, ~2 minutes)
```bash
sudo apt install cardpeek cardpeek-data
cardpeek
# Cardpeek might have SLE4442-specific handlers
```

### Option B: Use scriptor with APDU Script (Immediate)
SLE4442 has non-standard commands. Try alternative APDU sequence:
```bash
# Create file: sle4442-init.scr
# 00 A4 00 00 02 3F 00    # Select root
# 00 20 00 00 04 00 00 00 00  # Verify PIN (4-byte variant)
# 
# Run with:
scriptor sle4442-init.scr
```

### Option C: Build VSec from Source (Advanced)
```bash
git clone https://github.com/LudovicRousseau/vsec.git
cd vsec && make && sudo make install
# Then use: vsec -c (card info), vsec -i (initialize), etc.
```

### Option D: Contact Vendor (Most Reliable)
**Gialer Support:**
- Email: info@gialer.com or amz@smacarte.com
- Phone: +86 138-2376-1799
- WhatsApp: +86-13823761799

**Provide:**
- Card ATR: `3B 04 A2 13 10 91`
- Reader: HID OMNIKEY 3x21
- Issue: Card returns 0x00 0x20 on VERIFY command
- Ask for: Initialization tool, PIN recovery, vendor software

## Certificate Minting Workflow (Once Card is Unlocked)

```mermaid
graph LR
    A["1. Initialize Card<br/>(VSec or Gialer tool)"] --> B["2. Issue Certificate<br/>(Step-CA API)"]
    B --> C["3. Enroll Cert on Card<br/>(enrollment script)"]
    C --> D["4. Verify Certificate<br/>(cardpeek or VSec)"]
    D --> E["5. Deploy to Pi<br/>(systemd)"]
    
    style A fill:#ff9999
    style B fill:#99ff99
    style C fill:#ff9999
    style D fill:#99ff99
    style E fill:#99ff99
```

**Currently Blocked At:** Step 1 (card initialization)

## Recommended Installation

For immediate diagnostics:
```bash
# Install Cardpeek and documentation tools
sudo apt install cardpeek cardpeek-data
sudo apt install libchipcard-tools  # Alternative inspection

# Install APDU scripting support (for advanced testing)
sudo apt install emacs               # To edit APDU scripts
```

For full support:
1. **Get VSec** from vendor or build from source
2. **Contact Gialer** for their SLE4442 initialization tool
3. **Follow their workflow** for card setup
4. Then re-run our enrollment scripts

## Summary

**You have all the tools for PKCS#11 cards or already-initialized SLE4442 cards.**

**You're missing the SLE4442-specific initialization tool because:**
- SLE4442 is a memory card with vendor-specific management
- Standard tools (OpenSC, etc.) target cryptographic cards
- Gialer-provided tool is proprietary/vendor-specific
- VSec is available but not in standard Debian repos

**Next Step:** Contact Gialer with card ATR and ask for their initialization software or PIN recovery tool.
