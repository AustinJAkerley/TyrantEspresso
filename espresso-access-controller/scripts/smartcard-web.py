#!/usr/bin/env python3
"""
Web-based Smartcard Inspector
Run this and visit http://localhost:8888 in your browser
"""

import json
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
import uvicorn
import smartcard
from smartcard.util import toHexString
from smartcard.Exceptions import NoCardException

app = FastAPI(title="Smartcard Web Inspector")


@app.get("/", response_class=HTMLResponse)
async def index():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Smartcard Inspector</title>
        <style>
            body {
                font-family: monospace;
                max-width: 900px;
                margin: 50px auto;
                background: #f0f0f0;
                padding: 20px;
            }
            .container {
                background: white;
                padding: 20px;
                border-radius: 8px;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            }
            h1 {
                color: #333;
                border-bottom: 2px solid #0066cc;
                padding-bottom: 10px;
            }
            button {
                background: #0066cc;
                color: white;
                border: none;
                padding: 10px 20px;
                margin: 5px;
                border-radius: 4px;
                cursor: pointer;
                font-size: 14px;
            }
            button:hover {
                background: #0052a3;
            }
            .card-info {
                background: #f9f9f9;
                border: 1px solid #ddd;
                padding: 15px;
                margin: 10px 0;
                border-radius: 4px;
            }
            .card-info div {
                margin: 8px 0;
                display: flex;
            }
            .card-info label {
                font-weight: bold;
                width: 150px;
                color: #0066cc;
            }
            .status-ok {
                color: green;
            }
            .status-error {
                color: red;
            }
            .memory-dump {
                background: #1e1e1e;
                color: #00ff00;
                padding: 15px;
                border-radius: 4px;
                max-height: 300px;
                overflow-y: auto;
                font-size: 11px;
                line-height: 1.4;
                font-family: 'Courier New', monospace;
            }
            .loading {
                color: #666;
                font-style: italic;
            }
            .error {
                background: #ffe0e0;
                border: 1px solid #ff0000;
                color: #cc0000;
                padding: 10px;
                border-radius: 4px;
            }
            .success {
                background: #e0ffe0;
                border: 1px solid #00cc00;
                color: #006600;
                padding: 10px;
                border-radius: 4px;
            }
        </style>
    </head>
    <body>
        <div class="container">
            <h1>🔍 Smartcard Inspector</h1>
            
            <div>
                <button onclick="detectCard()">Detect Card</button>
                <button onclick="dumpMemory()">Memory Dump</button>
                <button onclick="location.reload()">Refresh</button>
            </div>
            
            <div id="status" class="loading">Ready. Insert card and click "Detect Card"</div>
            
            <div id="card-info" class="card-info" style="display:none;">
                <div>
                    <label>Status:</label>
                    <span id="status-value" class="status-ok">✓ Detected</span>
                </div>
                <div>
                    <label>Reader:</label>
                    <span id="reader-value"></span>
                </div>
                <div>
                    <label>Card Type:</label>
                    <span id="type-value"></span>
                </div>
                <div>
                    <label>ATR:</label>
                    <span id="atr-value"></span>
                </div>
                <div>
                    <label>Memory Size:</label>
                    <span id="memory-size-value"></span>
                </div>
                <div>
                    <label>Memory Readable:</label>
                    <span id="readable-value"></span>
                </div>
                <div>
                    <label>Memory Sample:</label>
                    <code id="sample-value"></code>
                </div>
            </div>
            
            <h3>Memory Dump</h3>
            <div id="memory-dump" class="memory-dump" style="display:none;"></div>
        </div>
        
        <script>
            async function detectCard() {
                document.getElementById('status').innerHTML = '<span class="loading">Detecting...</span>';
                
                try {
                    const response = await fetch('/api/detect');
                    const data = await response.json();
                    
                    if (data.error) {
                        document.getElementById('status').innerHTML = 
                            '<span class="error">✗ Error: ' + data.error + '</span>';
                        return;
                    }
                    
                    // Show card info
                    document.getElementById('status').innerHTML = 
                        '<span class="success">✓ Card Detected</span>';
                    document.getElementById('card-info').style.display = 'block';
                    document.getElementById('reader-value').textContent = data.reader;
                    document.getElementById('type-value').textContent = data.card_type;
                    document.getElementById('atr-value').textContent = data.atr;
                    document.getElementById('memory-size-value').textContent = data.memory_size + ' bytes';
                    document.getElementById('readable-value').textContent = 
                        data.memory_readable ? 'Yes' : 'No (Protected)';
                    document.getElementById('sample-value').textContent = 
                        data.memory_sample || '(none)';
                        
                } catch (error) {
                    document.getElementById('status').innerHTML = 
                        '<span class="error">✗ Error: ' + error.message + '</span>';
                }
            }
            
            async function dumpMemory() {
                document.getElementById('memory-dump').innerHTML = 
                    '<span class="loading">Reading memory...</span>';
                document.getElementById('memory-dump').style.display = 'block';
                
                try {
                    const response = await fetch('/api/dump');
                    const data = await response.json();
                    
                    if (data.error) {
                        document.getElementById('memory-dump').innerHTML = 
                            '<span class="error">Error: ' + data.error + '</span>';
                        return;
                    }
                    
                    // Format hex dump
                    let dump = '';
                    const hex = data.hex;
                    for (let i = 0; i < hex.length; i += 32) {
                        const addr = (i / 2).toString(16).padStart(2, '0');
                        const chunk = hex.substring(i, i + 32);
                        dump += '0x' + addr + ': ' + chunk.match(/.{1,2}/g).join(' ') + '\\n';
                    }
                    
                    document.getElementById('memory-dump').textContent = dump;
                        
                } catch (error) {
                    document.getElementById('memory-dump').innerHTML = 
                        '<span class="error">Error: ' + error.message + '</span>';
                }
            }
        </script>
    </body>
    </html>
    """


@app.get("/api/detect")
async def detect_card():
    """Detect and return card information"""
    try:
        readers = smartcard.System.readers()
        if not readers:
            return {"error": "No readers found"}
        
        try:
            connection = readers[0].createConnection()
            connection.connect()
        except NoCardException:
            return {"error": "No card in reader"}
        
        # Get ATR
        atr = connection.getATR()
        atr_hex = toHexString(atr)
        atr_str = atr_hex.replace(" ", "")
        
        # Identify card
        if "3B04A213" in atr_str:
            card_type = "SLE4442 (Gialer)"
            memory_size = 256
        else:
            card_type = "Unknown"
            memory_size = 0
        
        # Try to read memory
        memory_readable = False
        memory_sample = None
        
        try:
            apdu = [0x00, 0xB0, 0x00, 0x30, 0x10]
            response, sw1, sw2 = connection.transmit(apdu)
            if sw1 == 0x90 and sw2 == 0x00:
                memory_readable = True
                memory_sample = toHexString(response)
        except:
            pass
        
        connection.disconnect()
        
        return {
            "reader": str(readers[0])[:50],
            "atr": atr_hex,
            "card_type": card_type,
            "memory_size": memory_size,
            "memory_readable": memory_readable,
            "memory_sample": memory_sample,
        }
        
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/dump")
async def dump_memory():
    """Dump full card memory"""
    try:
        readers = smartcard.System.readers()
        if not readers:
            return {"error": "No readers"}
        
        connection = readers[0].createConnection()
        connection.connect()
        
        full_memory = ""
        for addr in range(0, 256, 32):
            apdu = [0x00, 0xB0, (addr >> 8) & 0xFF, addr & 0xFF, 32]
            response, sw1, sw2 = connection.transmit(apdu)
            if sw1 == 0x90 and sw2 == 0x00:
                full_memory += toHexString(response).replace(" ", "")
            else:
                break
        
        connection.disconnect()
        
        return {"hex": full_memory}
        
    except Exception as e:
        return {"error": str(e)}


if __name__ == "__main__":
    print("🌐 Starting Smartcard Web Inspector")
    print("   Open: http://localhost:8888")
    print("   Press Ctrl+C to stop")
    uvicorn.run(app, host="127.0.0.1", port=8888, log_level="error")
