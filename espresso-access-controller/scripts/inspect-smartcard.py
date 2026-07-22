#!/usr/bin/env python3
"""
Inspect smartcard structure and contents
Shows card type, ATR, memory layout, and any stored data
"""

import sys
import struct
from smartcard.System import readers
from smartcard.util import toHexString
from smartcard.Exceptions import NoCardException, SmartcardException


def print_card_info(connection):
    """Print basic card information"""
    print("\n" + "="*60)
    print("SMARTCARD INFORMATION")
    print("="*60)
    
    atr = connection.getATR()
    print(f"ATR (Answer To Reset): {toHexString(atr)}")
    
    # Identify card type from ATR
    atr_hex = toHexString(atr).replace(" ", "")
    if "3B04A213" in atr_hex:
        print("Card Type: SLE4442 Memory Card (Gialer)")
        print("Memory: 256 bytes total")
        print("  - 3 bytes: Security keys")
        print("  - 253 bytes: User memory")
        return "sle4442"
    else:
        print(f"Card Type: Unknown (matches ATR pattern)")
        return "unknown"


def read_memory_raw(connection, start_addr=0, length=32):
    """Read raw memory from card using SELECT/READ APDUs"""
    try:
        # SLE4442: Read operation (class 00, instruction B0)
        apdu = [0x00, 0xB0, (start_addr >> 8) & 0xFF, start_addr & 0xFF, length]
        response, sw1, sw2 = connection.transmit(apdu)
        
        if sw1 == 0x90 and sw2 == 0x00:
            return bytes(response)
        else:
            return None
    except Exception as e:
        print(f"Error reading: {e}")
        return None


def scan_memory(connection):
    """Scan card memory for data"""
    print("\n" + "="*60)
    print("MEMORY SCAN")
    print("="*60)
    
    # Read sectors
    for addr in [0x00, 0x20, 0x30, 0x40, 0x50, 0x60, 0x70, 0x80, 0x90, 0xA0, 0xB0, 0xC0, 0xD0, 0xE0, 0xF0]:
        data = read_memory_raw(connection, addr, 16)
        if data:
            hex_str = toHexString(data)
            ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
            print(f"0x{addr:02X}: {hex_str:<47} | {ascii_str}")
        else:
            print(f"0x{addr:02X}: (read failed)")


def check_certificate_structure(connection):
    """Look for X.509 certificate markers (0x30 81/82/83 = SEQUENCE tag)"""
    print("\n" + "="*60)
    print("CERTIFICATE SCAN")
    print("="*60)
    
    # Look for DER-encoded certificate markers (SEQUENCE tag)
    for addr in range(0x00, 256, 8):
        data = read_memory_raw(connection, addr, 4)
        if data and len(data) >= 2:
            if data[0] == 0x30:  # DER SEQUENCE tag
                if data[1] in [0x81, 0x82, 0x83]:  # Length encoding forms
                    print(f"✓ Potential certificate found at offset 0x{addr:02X}")
                    print(f"  Header: {toHexString(data)}")
                    # Read more bytes to analyze
                    full_data = read_memory_raw(connection, addr, 32)
                    if full_data:
                        print(f"  Data: {toHexString(full_data)}")


def main():
    try:
        # Find readers
        card_readers = readers()
        if not card_readers:
            print("❌ No smartcard readers found")
            print("Install PC/SC: sudo apt-get install pcscd pcsc-tools libpcsclite-dev")
            sys.exit(1)
        
        reader = card_readers[0]
        print(f"Using reader: {reader}")
        
        # Connect to card
        try:
            connection = reader.createConnection()
            connection.connect()
            print("✅ Card connected")
        except NoCardException:
            print("❌ No card in reader")
            sys.exit(1)
        
        # Get card info
        card_type = print_card_info(connection)
        
        # Scan memory
        scan_memory(connection)
        
        # Check for certificates
        check_certificate_structure(connection)
        
        # Summary
        print("\n" + "="*60)
        print("NEXT STEPS")
        print("="*60)
        if card_type == "sle4442":
            print("This is an SLE4442 memory card.")
            print("\nTo enroll a certificate:")
            print("  1. Issue certificate: curl -X POST http://localhost:8080/api/admin/certificates/issue ...")
            print("  2. Enroll onto card: ./scripts/enroll-sle4442.sh cert.pem ca.pem")
            print("\nTo inspect after enrollment:")
            print("  ./scripts/inspect-smartcard.py")
        
        connection.disconnect()
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
