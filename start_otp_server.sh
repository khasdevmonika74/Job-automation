#!/bin/bash
# Start OTP API Service with ngrok

echo "========================================================================"
echo "Starting OTP API Service"
echo "========================================================================"

# Get the directory where this script is located
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$SCRIPT_DIR/.env"

# Check if ngrok is installed
if ! command -v ngrok &> /dev/null; then
    echo "ERROR: ngrok not found. Install: sudo snap install ngrok"
    exit 1
fi

# Cleanup existing processes
pkill -9 ngrok 2>/dev/null
pkill -9 -f "otp_api_service" 2>/dev/null
pkill -9 -f "python.*5000" 2>/dev/null
sleep 2

# Check .env file
if [ ! -f "$ENV_FILE" ]; then
    echo "ERROR: .env file not found. Run: cp example.env .env"
    exit 1
fi

# Get token from .env
NGROK_TOKEN=$(grep "^NGROK_AUTHTOKEN=" "$ENV_FILE" | cut -d '=' -f2- | tr -d '\r\n' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
if [ -z "$NGROK_TOKEN" ]; then
    echo "ERROR: NGROK_AUTHTOKEN is empty in .env file"
    exit 1
fi

# Configure ngrok
ngrok config add-authtoken "$NGROK_TOKEN" > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "ERROR: Failed to configure ngrok token"
    exit 1
fi

# Get port from .env
OTP_PORT=5000
ENV_PORT=$(grep "^OTP_SERVER_PORT=" "$ENV_FILE" | cut -d '=' -f2- | tr -d '\r\n' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
if [ -n "$ENV_PORT" ]; then
    OTP_PORT=$ENV_PORT
fi

# Check virtual environment
if [ ! -d "venv" ]; then
    echo "ERROR: Virtual environment not found. Run: python3 -m venv venv"
    exit 1
fi

source venv/bin/activate

# Install dependencies if needed
if ! python -c "import flask" 2>/dev/null; then
    pip install -q flask requests python-dotenv
fi

# Start ngrok
ngrok http $OTP_PORT > /tmp/ngrok_otp.log 2>&1 &
NGROK_PID=$!
sleep 5

# Get public URL
for i in {1..10}; do
    PUBLIC_URL=$(curl -s http://localhost:4040/api/tunnels 2>/dev/null | python3 -c "import sys, json; data=json.load(sys.stdin); tunnels=[t for t in data.get('tunnels', []) if t.get('proto')=='https']; print(tunnels[0]['public_url'] if tunnels else '')" 2>/dev/null)
    if [ -n "$PUBLIC_URL" ]; then
        break
    fi
    sleep 1
done

if [ -z "$PUBLIC_URL" ]; then
    echo "ERROR: Failed to get public URL"
    cat /tmp/ngrok_otp.log
    exit 1
fi

# Verify ngrok is running
if ! ps -p $NGROK_PID > /dev/null 2>&1; then
    echo "ERROR: ngrok died"
    exit 1
fi

# Display info
echo "OTP SERVER READY"
echo "Local:  http://localhost:$OTP_PORT"
echo "Public: $PUBLIC_URL"
echo "Press Ctrl+C to stop"
echo ""

# Trap Ctrl+C
trap 'kill $NGROK_PID 2>/dev/null; exit 0' INT TERM

# Start Flask server
python otp_api_service.py --skip-ngrok --port $OTP_PORT

