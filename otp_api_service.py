#!/usr/bin/env python3
"""
OTP API Service - Terminal-based OTP Input Server with ngrok
Provides a REST API that prompts for OTP in terminal when requested.
Uses ngrok to create a public URL accessible by Skyvern.
"""

from flask import Flask, jsonify, request
from threading import Thread, Lock
import time
import sys
import subprocess
import requests
import os
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)

# Thread-safe OTP storage
otp_storage = {}
otp_lock = Lock()
request_counter = 0


class OTPService:
    """Manages OTP requests and terminal input"""
    
    def __init__(self):
        self.pending_requests = {}
        self.completed_otps = {}
        self.lock = Lock()
        self.request_id = 0
    
    def request_otp(self, identifier):
        """
        Request OTP for a specific identifier (email/phone)
        Returns the OTP code (waits for user input if not available)
        """
        with self.lock:
            # Check if OTP already exists for this identifier
            if identifier in self.completed_otps:
                otp = self.completed_otps[identifier]
                del self.completed_otps[identifier]  # Clear after use
                return otp
            
            # Create new request
            self.request_id += 1
            request_id = self.request_id
            self.pending_requests[identifier] = {
                'request_id': request_id,
                'timestamp': datetime.now(),
                'otp': None
            }
        
        # Prompt user in terminal
        print(f"\nOTP REQUIRED - Account: {identifier}")

        # Get OTP from user
        while True:
            try:
                otp = input("Enter OTP: ").strip()

                if not otp:
                    print("ERROR: OTP cannot be empty")
                    continue

                # Store OTP
                with self.lock:
                    if identifier in self.pending_requests:
                        self.pending_requests[identifier]['otp'] = otp
                        self.completed_otps[identifier] = otp
                        del self.pending_requests[identifier]

                print(f"OTP sent: {otp} to successfully\n")
                return otp

            except KeyboardInterrupt:
                print("\nOTP cancelled")
                return None
            except Exception as e:
                print(f"ERROR: {e}")
                continue
    
    def get_otp(self, identifier):
        """Get OTP if available (non-blocking)"""
        with self.lock:
            return self.completed_otps.get(identifier)
    
    def clear_otp(self, identifier):
        """Clear OTP after use"""
        with self.lock:
            if identifier in self.completed_otps:
                del self.completed_otps[identifier]


# Global OTP service instance
otp_service = OTPService()


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'service': 'OTP API Service',
        'timestamp': datetime.now().isoformat()
    })


@app.route('/otp/<identifier>', methods=['GET'])
def get_otp(identifier):
    """
    Get OTP for a specific identifier
    If OTP not available, prompts user in terminal and waits

    Usage: GET /otp/user@example.com
    Returns: {"verification_code": "123456"}
    """
    otp = otp_service.request_otp(identifier)

    if otp:
        return jsonify({'verification_code': otp})
    else:
        return jsonify({'verification_code': None, 'error': 'OTP cancelled'}), 400


@app.route('/otp/<identifier>/check', methods=['GET'])
def check_otp(identifier):
    """
    Check if OTP is available (non-blocking)
    
    Usage: GET /otp/user@example.com/check
    Returns: {"verification_code": "123456"} or {"verification_code": null}
    """
    otp = otp_service.get_otp(identifier)
    return jsonify({'verification_code': otp})


@app.route('/otp/<identifier>', methods=['POST'])
def submit_otp(identifier):
    """Handle POST /otp/<identifier>.

    Supports two behaviours:
    1) PUSH mode  – external system sends JSON {"otp": "123456"}
       We simply store it and return 200.
    2) PULL mode  – caller sends an *empty* POST (no JSON body).
       We treat this exactly like GET /otp/<identifier>:
       - Prompt user for OTP in the terminal
       - Wait until user enters code
       - Return {"verification_code": "123456"}

    Skyvern currently seems to be using mode (2), i.e. POST with no body.
    """


    # Use silent=True so we don't error on invalid / empty JSON
    data = request.get_json(silent=True)

    # Case 1: No JSON or no 'otp' field  → treat as PULL request
    if not data or 'otp' not in data:
        print("   No JSON body with 'otp' field → treating as PULL request")
        print("   Behaving like GET /otp/<identifier> (will ask you for OTP)")

        # This will block until user enters OTP
        otp = otp_service.request_otp(identifier)

        if otp:
            return jsonify({'verification_code': otp})
        else:
            return jsonify({'verification_code': None, 'error': 'OTP cancelled'}), 400

    # Case 2: JSON body with explicit 'otp'  → PUSH mode
    otp = data.get('otp')

    if not otp:
        return jsonify({'error': 'OTP is required in JSON body'}), 400

    with otp_service.lock:
        otp_service.completed_otps[identifier] = otp

    print(f" OTP submitted via API for {identifier}: {otp}")
    return jsonify({'status': 'success', 'message': 'OTP stored'})


def configure_ngrok_authtoken():
    """Auto-configure ngrok with authtoken from .env file"""
    token = os.getenv("NGROK_AUTHTOKEN")

    if not token:
        print("ERROR: NGROK_AUTHTOKEN not found in .env file")
        return False

    try:
        result = subprocess.run(
            ['ngrok', 'config', 'add-authtoken', token],
            capture_output=True,
            text=True
        )
        return result.returncode == 0
    except Exception:
        return False


def start_ngrok(port=5000):
    """Start ngrok tunnel and return public URL"""
    try:
        # Find ngrok executable
        import shutil
        ngrok_path = shutil.which('ngrok')

        if not ngrok_path:
            # Try common paths
            for path in ['/snap/bin/ngrok', '/usr/local/bin/ngrok', '/usr/bin/ngrok']:
                if subprocess.run(['test', '-f', path], capture_output=True).returncode == 0:
                    ngrok_path = path
                    break

        if not ngrok_path:
            raise FileNotFoundError("ngrok not found in PATH")

        # Check if ngrok is configured
        config_check = subprocess.run(
            [ngrok_path, 'config', 'check'],
            capture_output=True,
            text=True
        )

        if config_check.returncode != 0:
            print("WARNING: ngrok not configured, attempting auto-configuration...")
            if not configure_ngrok_authtoken():
                print("ERROR: Auto-configuration failed")
                print("Please configure manually: ngrok config add-authtoken YOUR_TOKEN")
                return None, None

        # Kill any existing ngrok processes (free tier allows only 1 tunnel)
        try:
            result = subprocess.run(['pgrep', '-x', 'ngrok'], capture_output=True)
            if result.returncode == 0:
                subprocess.run(['pkill', '-9', 'ngrok'], capture_output=True)
                time.sleep(1)
        except Exception:
            pass

        # Start ngrok
        ngrok_process = subprocess.Popen(
            [ngrok_path, 'http', str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        time.sleep(3)

        # Check if process is still running
        if ngrok_process.poll() is not None:
            return None, None

        # Get ngrok public URL
        for attempt in range(20):
            try:
                response = requests.get('http://localhost:4040/api/tunnels', timeout=2)
                if response.status_code == 200:
                    tunnels = response.json().get('tunnels', [])
                    for tunnel in tunnels:
                        if tunnel.get('proto') == 'https':
                            public_url = tunnel['public_url']
                            print(f"ngrok: {public_url}")
                            return public_url, ngrok_process
                time.sleep(1)
            except Exception:
                time.sleep(1)

        return None, ngrok_process

    except FileNotFoundError:
        print("ERROR: ngrok not found. Install: sudo snap install ngrok")
        return None, None
    except Exception as e:
        print(f"ERROR: {e}")
        return None, None


def run_flask_server(port=5000):
    """Run Flask server with ngrok"""
    print("\n" + "="*70)
    print("� OTP API SERVICE WITH NGROK")
    print("="*70)

    # Start ngrok tunnel
    public_url, ngrok_process = start_ngrok(port)

    if not public_url:
        print("\nWARNING: Running without ngrok (localhost only)")
        print("Skyvern will NOT be able to access this server!")
        print("\n To enable ngrok:")
        print("   1. Sign up at https://ngrok.com")
        print("   2. Get your authtoken")
        print("   3. Run: ngrok config add-authtoken YOUR_TOKEN")
        print("="*70)
    else:
        print("\n" + "="*70)
        print(" SERVER INFORMATION")
        print("="*70)
        print(f" Local URL: http://localhost:{port}")
        print(f" Public URL: {public_url}")
        print(f" Health Check: {public_url}/health")
        print(f"OTP: {public_url}/otp/<identifier>")

    try:
        app.run(host='0.0.0.0', port=port, debug=False, use_reloader=False)
    finally:
        if ngrok_process:
            ngrok_process.terminate()
            ngrok_process.wait()


if __name__ == '__main__':
    import argparse

    # Get default port from environment variable
    default_port = int(os.getenv("OTP_SERVER_PORT", "5000"))

    parser = argparse.ArgumentParser(description='OTP API Service')
    parser.add_argument('--port', type=int, default=default_port, help=f'Port to run server on (default: {default_port})')
    parser.add_argument('--skip-ngrok', action='store_true', help='Skip ngrok startup (ngrok already running)')
    args = parser.parse_args()
    
    try:
        if args.skip_ngrok:
            app.run(host='0.0.0.0', port=args.port, debug=False, use_reloader=False)
        else:
            run_flask_server(port=args.port)
    except KeyboardInterrupt:
        sys.exit(0)

