#!/usr/bin/env bash
set -u
echo "[OWNER] Cutting ONLY NATOK active call & audio (keeping VNC/login alive)..."
cd ~/NATOK 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio.py stop 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio.py hangup 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio2.py stop 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio2.py hangup 2>/dev/null || true
pkill -9 -f "device=SiyamSink3" 2>/dev/null || true
pkill -9 -f "device=SiyamSink4" 2>/dev/null || true
echo "[DONE] NATOK call & audio stopped. VNC (:101/5902), login & your :99/:100 calls are untouched."
