#!/bin/bash
# start.sh
# Entry point for the SWF to Video Web Dashboard

echo "╔══════════════════════════════════════════════════╗"
echo "║       SWF to Video Dashboard Launcher            ║"
echo "╚══════════════════════════════════════════════════╝"

# Check for Python
if ! command -v python3 &> /dev/null; then
    echo "✗ python3 could not be found. Please install Python 3."
    exit 1
fi

# Check for ffmpeg, download if missing
if ! command -v ffmpeg &> /dev/null && [ ! -f "tools/ffmpeg" ]; then
    echo "▶ FFmpeg not found. Downloading static build..."
    wget -qO ffmpeg.tar.xz "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
    tar -xf ffmpeg.tar.xz
    mv ffmpeg-*-amd64-static/ffmpeg tools/ffmpeg
    mv ffmpeg-*-amd64-static/ffprobe tools/ffprobe
    rm -rf ffmpeg-*-amd64-static ffmpeg.tar.xz
    echo "✓ FFmpeg downloaded."
fi

# Ensure ruffle has execute permissions
chmod +x tools/ruffle_exporter
if [ -f "tools/ffmpeg" ]; then
    chmod +x tools/ffmpeg
    chmod +x tools/ffprobe
    export PATH="$(pwd)/tools:$PATH"
fi

# Setup python environment
echo "▶ Setting up Python environment..."
export PATH="$HOME/.local/bin:$PATH"
python3 -m pip install -q --user Flask --break-system-packages

echo "▶ Starting Web Dashboard..."
export FLASK_APP=app/main.py
export FLASK_ENV=development
python3 -m flask run --host=0.0.0.0 --port=5000
