# Web Automation with Skyvern

Automated job application system using Skyvern with OTP verification support.

## Project Structure

```
web_automation/
├── main.py                 # Main automation script
├── otp_api_service.py      # OTP server with ngrok
├── skyvern_apply.py        # Skyvern API wrapper
├── start_otp_server.sh     # Start OTP server
└── .env                    # Configuration
```

## Quick Start

### 1. Prerequisites

- Python 3.8+
- Skyvern running locally (http://localhost:8000)
- ngrok installed and authenticated

### 2. Setup

```bash
# Install dependencies
source venv/bin/activate
pip install -r requirements.txt

# Configure environment
cp example.env .env
nano .env  # Edit with your values
```

Required `.env` values:
- `SKYVERN_API_KEY` - Your Skyvern API key
- `RESUME_URL` - Google Drive link to resume
- `TOTP_IDENTIFIER` - Your email for OTP
- `NGROK_AUTHTOKEN` - Your ngrok token

### 3. Install ngrok

```bash
# Mac
brew install ngrok

# Linux
sudo snap install ngrok

# Authenticate
ngrok config add-authtoken YOUR_TOKEN
```

Get token from: https://dashboard.ngrok.com/get-started/your-authtoken

### 4. Run

**Terminal 1 - Start OTP Server:**
```bash
./start_otp_server.sh
```

**Terminal 2 - Run Automation:**
```bash
python main.py
```

## How It Works

### Two-Process Architecture

1. **OTP Service** (Terminal 1) - Flask server with ngrok tunnel
2. **Main Script** (Terminal 2) - Submits jobs to Skyvern

### OTP Flow

```
Job Site → Skyvern → OTP Service → You (Terminal Input) → Skyvern → Job Site
```

1. Skyvern detects OTP field on job site
2. Polls your OTP service endpoint
3. You enter OTP in Terminal 1 when prompted
4. Skyvern receives OTP and submits to job site

### Configuration

Edit `main.py` to add job URLs:
```python
JOB_URLS = [
    "https://job-url-1.com",
    "https://job-url-2.com",
]
```

## Files

- `otp_api_service.py` - OTP server (Flask + ngrok)
- `main.py` - Main automation script
- `skyvern_apply.py` - Skyvern API client
- `start_otp_server.sh` - Startup script

## Troubleshooting

### OTP server not running
```bash
# Start OTP service first in Terminal 1
./start_otp_server.sh
# Wait for ngrok URL, then run main.py in Terminal 2
```

### ngrok issues
```bash
# Authenticate ngrok
ngrok config add-authtoken YOUR_TOKEN

# Check if port 5000 is in use
lsof -i :5000
kill -9 <PID>

# Test ngrok manually
ngrok http 5000
```

### Check status
```bash
# OTP service health
curl http://localhost:5000/health

# ngrok tunnel
curl http://localhost:4040/api/tunnels
```

## Commands

```bash
# Terminal 1 - Start OTP server
./start_otp_server.sh

# Terminal 2 - Run automation
python main.py

# Stop - Press Ctrl+C in both terminals
```

