#!/usr/bin/env bash
set -u
echo "[OWNER] Dropping NATOK active call instantly (keeping VNC :101/5902 & login alive)..."
cd ~/NATOK 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio.py stop 2>/dev/null || true
python3 /home/leader/NATOK/messenger_call_audio2.py stop 2>/dev/null || true
pkill -9 -f "device=SiyamSink3" 2>/dev/null || true
pkill -9 -f "device=SiyamSink4" 2>/dev/null || true
pkill -9 -f "messenger_browser_profile_3" 2>/dev/null || true
pkill -9 -f "messenger_browser_profile_4" 2>/dev/null || true
rm -f /home/leader/NATOK/messenger_browser_profile_3/Singleton* /home/leader/NATOK/messenger_browser_profile_4/Singleton* 2>/dev/null || true
sleep 1
if [ -S /tmp/.X11-unix/X101 ]; then
  setsid env DISPLAY=:101 python3 /home/leader/NATOK/messenger_call_audio.py login >/tmp/login101.log 2>&1 &
fi
echo "[DONE] NATOK call dropped & Messenger home reopened. VNC 5902 & your :99/:100 calls are untouched."
