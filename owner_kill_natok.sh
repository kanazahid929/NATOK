#!/usr/bin/env bash
set -u
echo "[OWNER] Hanging up & stopping NATOK calls (slots 3 & 4)..."
cd ~/NATOK 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio.py hangup 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio2.py hangup 2>/dev/null || true
sleep 1
pkill -9 -f "/home/leader/NATOK/messenger_call_audio" 2>/dev/null || true
pkill -9 -f "messenger_browser_profile_3" 2>/dev/null || true
pkill -9 -f "messenger_browser_profile_4" 2>/dev/null || true
pkill -9 -f "device=SiyamSink3" 2>/dev/null || true
pkill -9 -f "device=SiyamSink4" 2>/dev/null || true
pkill -9 -f "Xvfb :101" 2>/dev/null || true
pkill -9 -f "Xvfb :102" 2>/dev/null || true
pkill -9 -f "x11vnc.*5902" 2>/dev/null || true
pkill -9 -f "x11vnc.*5903" 2>/dev/null || true
echo "[DONE] NATOK call, daemon & audio stopped. Your own :99/:100 calls are untouched."
