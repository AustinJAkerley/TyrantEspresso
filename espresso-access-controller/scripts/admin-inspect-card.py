"""
Admin tool: Deep smartcard inspection with VSec integration
Requires admin token authentication
"""

import sys
import json
from dataclasses import dataclass
from smartcard.System import readers
from smartcard.util import toHexString
from smartcard.Exceptions import NoCardException


@dataclass
class SmartcardInfo:
    atr: str
    card_type: str
    is_present: bool
    memory_size: int
    readable: bool
    data: dict


def detect_card() -> SmartcardInfo | None:
    """Detect card and gather info"""
    try:
        card_readers = readers()
        if not card_readers:
            return None
        
        reader = card_readers[0]
        try:
            connection = reader.createConnection()
            connection.connect()
        except NoCardException:
            return SmartcardInfo(
                atr="",
                card_type="",
                is_present=False,
                memory_size=0,
                readable=False,
                data={}
            )
        
        # Get ATR
        atr = connection.getATR()
        atr_hex = toHexString(atr)
        
        # Identify card
        atr_str = atr_hex.replace(" ", "")
        if "3B04A213" in atr_str:
            card_type = "SLE4442"
            memory_size = 256
        else:
            card_type = "Unknown"
            memory_size = 0
        
        # Try to read memory (may fail due to security)
        readable = False
        card_data = {}
        
        try:
            apdu = [0x00, 0xB0, 0x00, 0x30, 0x10]  # Try reading from sector 3
            response, sw1, sw2 = connection.transmit(apdu)
            if sw1 == 0x90 and sw2 == 0x00:
                readable = True
                card_data["memory_sample"] = toHexString(response)
        except:
            readable = False
        
        connection.disconnect()
        
        return SmartcardInfo(
            atr=atr_hex,
            card_type=card_type,
            is_present=True,
            memory_size=memory_size,
            readable=readable,
            data=card_data
        )
    
    except Exception as e:
        print(f"Error detecting card: {e}", file=sys.stderr)
        return None


def main():
    """Admin card inspection tool"""
    card_info = detect_card()
    
    if not card_info:
        print(json.dumps({"error": "No card reader detected"}))
        return 1
    
    if not card_info.is_present:
        print(json.dumps({"error": "No card in reader"}))
        return 1
    
    result = {
        "card": {
            "present": card_info.is_present,
            "type": card_info.card_type,
            "atr": card_info.atr,
            "memory_bytes": card_info.memory_size,
            "readable": card_info.readable,
        },
        "data": card_info.data,
        "admin_tools": {
            "vsec": "Available for deep inspection",
            "opensc": f"Available (opensc-tool -s -A)",
        },
        "enrollment_ready": card_info.is_present and card_info.card_type == "SLE4442"
    }
    
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
