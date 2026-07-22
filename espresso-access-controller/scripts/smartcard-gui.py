#!/usr/bin/env python3
"""
GUI Smartcard Inspector for SLE4442 cards
Uses PySimpleGUI for cross-platform GUI

Based on SLE4442 APDU commands from:
https://github.com/hvfrancesco/SLE4442-Card-Manager
"""

import sys
import json
import subprocess
from datetime import datetime

try:
    import PySimpleGUI as sg
except ImportError:
    print("Installing PySimpleGUI...")
    subprocess.run([sys.executable, "-m", "pip", "install", "PySimpleGUI"], check=True)
    import PySimpleGUI as sg

import smartcard
from smartcard.util import toHexString
from smartcard.Exceptions import NoCardException


# SLE4442 APDU Commands (from hvfrancesco/SLE4442-Card-Manager)
# These are different from ISO/IEC 7816 standard commands!
SLE4442_SELECT = [0xFF, 0xA4, 0x00, 0x00, 0x01, 0x06]
SLE4442_READ = [0xFF, 0xB0, 0x00]           # + address (2 bytes) + length
SLE4442_WRITE = [0xFF, 0xD0, 0x00]          # + address (2 bytes) + length + data
SLE4442_UNLOCK = [0xFF, 0x20, 0x00, 0x00, 0x03]  # + 3-byte PIN
SLE4442_CHANGE_PIN = [0xFF, 0xD2, 0x00, 0x01, 0x03]  # + new 3-byte PIN
SLE4442_READ_PROTECTION = [0xFF, 0xB2, 0x00, 0x00, 0x04]
SLE4442_WRITE_PROTECTION = [0xFF, 0xD1, 0x00]  # + address (2 bytes) + length + data


class SmartcardInspector:
    def __init__(self):
        self.card_info = None
        self.last_error = None
    
    def detect_card(self):
        """Detect and get card information"""
        try:
            readers = smartcard.System.readers()
            if not readers:
                self.last_error = "No smartcard readers found"
                return None
            
            reader = readers[0]
            
            try:
                connection = reader.createConnection()
                connection.connect()
            except NoCardException:
                self.last_error = "No card in reader"
                return None
            
            # Get ATR
            atr = connection.getATR()
            atr_hex = toHexString(atr)
            atr_str = atr_hex.replace(" ", "")
            
            # Identify card
            if "3B04A213" in atr_str:
                card_type = "SLE4442 (Gialer Memory Card)"
                memory_size = 256
            else:
                card_type = "Unknown/Other"
                memory_size = 0
            
            # Try SLE4442 SELECT command first
            memory_readable = False
            memory_sample = None
            
            try:
                # SLE4442 SELECT: FF A4 00 00 01 06
                response, sw1, sw2 = connection.transmit(SLE4442_SELECT)
                if sw1 == 0x90 and sw2 == 0x00:
                    # Now try to read sector 3 (bytes 0x30-0x3F)
                    # SLE4442 READ: FF B0 00 [address high] [address low] [length]
                    read_apdu = SLE4442_READ + [0x00, 0x30, 0x10]  # Read 16 bytes from 0x30
                    response, sw1, sw2 = connection.transmit(read_apdu)
                    if sw1 == 0x90 and sw2 == 0x00:
                        memory_readable = True
                        memory_sample = toHexString(response)
            except:
                memory_readable = False
            
            connection.disconnect()
            
            self.card_info = {
                "reader": str(reader),
                "atr": atr_hex,
                "card_type": card_type,
                "memory_size": memory_size,
                "memory_readable": memory_readable,
                "memory_sample": memory_sample,
                "detected_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            
            return self.card_info
            
        except Exception as e:
            self.last_error = f"Error: {e}"
            return None
    
    def dump_memory(self):
        """Dump full card memory using SLE4442 commands"""
        try:
            readers = smartcard.System.readers()
            if not readers:
                return None
            
            connection = readers[0].createConnection()
            connection.connect()
            
            # SELECT first
            connection.transmit(SLE4442_SELECT)
            
            full_memory = bytes()
            for addr in range(0, 256, 16):
                # SLE4442 READ: FF B0 00 [addr_high] [addr_low] [length]
                read_apdu = SLE4442_READ + [(addr >> 8) & 0xFF, addr & 0xFF, 16]
                response, sw1, sw2 = connection.transmit(read_apdu)
                if sw1 == 0x90 and sw2 == 0x00:
                    full_memory += bytes(response)
                else:
                    # Stop on error
                    break
            
            connection.disconnect()
            return toHexString(full_memory)
            
        except Exception as e:
            self.last_error = f"Dump error: {e}"
            return None
    
    def test_pin(self, pin_str):
        """Test PIN unlock on SLE4442 card
        
        Uses SLE4442-specific UNLOCK command (0xFF 0x20 0x00 0x00 0x03)
        Standard ISO/IEC 7816 VERIFY (0x00 0x20) doesn't work with SLE4442!
        
        Args:
            pin_str: PIN as hex string (e.g., "FFFFFF", "000000")
        
        Returns:
            Tuple of (success: bool, status_code: str, message: str)
        """
        try:
            readers = smartcard.System.readers()
            if not readers:
                return False, "XXXX", "No readers found"
            
            connection = readers[0].createConnection()
            connection.connect()
            
            # Convert PIN string to bytes
            try:
                pin_bytes = bytes.fromhex(pin_str)
            except ValueError:
                return False, "XXXX", f"Invalid hex format: {pin_str}"
            
            # SLE4442 PIN must be exactly 3 bytes
            if len(pin_bytes) < 3:
                # Pad with zeros
                pin_bytes = pin_bytes + bytes(3 - len(pin_bytes))
            elif len(pin_bytes) > 3:
                # Truncate to 3 bytes
                pin_bytes = pin_bytes[:3]
            
            # Build SLE4442 UNLOCK command: FF 20 00 00 03 [3-byte PIN]
            unlock_apdu = list(SLE4442_UNLOCK) + list(pin_bytes)
            
            response, sw1, sw2 = connection.transmit(unlock_apdu)
            status_code = f"{sw1:02X} {sw2:02X}"
            
            connection.disconnect()
            
            # Interpret response
            if sw1 == 0x90 and sw2 == 0x00:
                return True, status_code, "✓ PIN VERIFIED! Card unlocked."
            elif sw1 == 0x63:
                remaining = sw2 & 0x0F
                return False, status_code, f"Wrong PIN - {remaining} attempts left"
            elif sw1 == 0x69 and sw2 == 0x82:
                return False, status_code, "Security status not satisfied"
            elif sw1 == 0x69 and sw2 == 0x83:
                return False, status_code, "Authentication blocked/locked"
            elif sw1 == 0xFF:
                return False, status_code, "Card not responding (check reader)"
            else:
                return False, status_code, f"Response: {status_code}"
            
        except Exception as e:
            self.last_error = f"PIN test error: {e}"
            return False, "XXXX", str(e)


def main():
    sg.theme('DarkBlue3')
    
    inspector = SmartcardInspector()
    
    layout = [
        [sg.Text('SLE4442 Smartcard Inspector', font=('Arial', 16, 'bold'))],
        [sg.Text('_' * 60)],
        
        [sg.Button('Detect Card', size=(15, 1)), 
         sg.Button('Refresh', size=(15, 1)),
         sg.Button('Memory Dump', size=(15, 1)),
         sg.Button('Exit', size=(15, 1))],
        
        [sg.Text('_' * 60)],
        
        # Info panel
        [sg.Frame('Card Information', [
            [sg.Text('Status:', size=(15, 1)), 
             sg.Text('Not detected', key='STATUS', size=(40, 1))],
            [sg.Text('Reader:', size=(15, 1)), 
             sg.Text('', key='READER', size=(40, 1))],
            [sg.Text('Card Type:', size=(15, 1)), 
             sg.Text('', key='CARD_TYPE', size=(40, 1))],
            [sg.Text('ATR:', size=(15, 1)), 
             sg.Text('', key='ATR', size=(40, 1))],
            [sg.Text('Memory Size:', size=(15, 1)), 
             sg.Text('', key='MEMORY_SIZE', size=(40, 1))],
            [sg.Text('Memory Readable:', size=(15, 1)), 
             sg.Text('', key='MEMORY_READ', size=(40, 1))],
            [sg.Text('Detected At:', size=(15, 1)), 
             sg.Text('', key='DETECTED_AT', size=(40, 1))],
        ])],
        
        # PIN Testing panel
        [sg.Frame('PIN Verification (SLE4442)', [
            [sg.Text('Test PIN (hex 3 bytes):', size=(20, 1)), 
             sg.InputText('FFFFFF', key='PIN_INPUT', size=(20, 1)),
             sg.Button('Test PIN', size=(15, 1))],
            [sg.Text('Default (Gialer):', size=(20, 1)), 
             sg.Text('FFFFFF (all ones), 000000 (all zeros)', size=(40, 1), text_color='gray')],
            [sg.Text('Format:', size=(20, 1)), 
             sg.Text('Hex only (e.g., FF00AA), will pad/truncate to 3 bytes', size=(40, 1), text_color='gray')],
            [sg.Text('Result:', size=(20, 1)), 
             sg.Text('', key='PIN_RESULT', size=(40, 1))],
            [sg.Text('Status Code:', size=(20, 1)), 
             sg.Text('', key='PIN_STATUS', size=(40, 1), text_color='yellow')],
        ])],
        
        # Memory sample
        [sg.Frame('Memory Sample (Sector 3)', [
            [sg.Multiline(size=(70, 5), key='MEMORY_SAMPLE', disabled=True)],
        ])],
        
        # Memory dump
        [sg.Frame('Full Memory Dump', [
            [sg.Multiline(size=(70, 10), key='MEMORY_DUMP', disabled=True)],
        ])],
        
        # Messages
        [sg.Text('Ready', key='MESSAGE', size=(70, 1))],
    ]
    
    window = sg.Window('Smartcard Inspector', layout, finalize=True)
    
    while True:
        event, values = window.read()
        
        if event == sg.WINDOW_CLOSED or event == 'Exit':
            break
        
        elif event == 'Detect Card' or event == 'Refresh':
            window['MESSAGE'].update('Detecting card...')
            window.refresh()
            
            info = inspector.detect_card()
            
            if info:
                window['STATUS'].update('✓ Card Detected')
                window['READER'].update(info['reader'][:50])
                window['CARD_TYPE'].update(info['card_type'])
                window['ATR'].update(info['atr'])
                window['MEMORY_SIZE'].update(f"{info['memory_size']} bytes")
                window['MEMORY_READ'].update(
                    f"Yes - {info['memory_sample'][:40] if info['memory_sample'] else 'N/A'}"
                    if info['memory_readable'] else "No (Protected)"
                )
                window['DETECTED_AT'].update(info['detected_at'])
                
                if info['memory_sample']:
                    window['MEMORY_SAMPLE'].update(info['memory_sample'])
                
                window['MESSAGE'].update('✓ Card detected successfully')
            else:
                window['STATUS'].update('✗ Not Detected')
                window['MESSAGE'].update(f'✗ {inspector.last_error}')
        
        elif event == 'Memory Dump':
            window['MESSAGE'].update('Dumping full memory (this may take a moment)...')
            window.refresh()
            
            dump = inspector.dump_memory()
            if dump:
                window['MEMORY_DUMP'].update(dump)
                window['MESSAGE'].update('✓ Memory dump complete')
            else:
                window['MESSAGE'].update(f'✗ Dump failed: {inspector.last_error}')
        
        elif event == 'Test PIN':
            pin_input = values['PIN_INPUT'].strip()
            if not pin_input:
                window['PIN_RESULT'].update('✗ Enter a PIN (hex format)')
                window['PIN_STATUS'].update('')
                continue
            
            window['MESSAGE'].update(f'Testing PIN: {pin_input}...')
            window.refresh()
            
            success, status_code, message = inspector.test_pin(pin_input)
            
            if success:
                window['PIN_RESULT'].update(message, text_color='green')
            else:
                window['PIN_RESULT'].update(message, text_color='red')
            
            window['PIN_STATUS'].update(status_code)
            window['MESSAGE'].update(f'✓ PIN test complete: {status_code}')
    
    window.close()


if __name__ == "__main__":
    main()
