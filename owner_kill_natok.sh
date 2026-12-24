#!/usr/bin/env bash
# Owner Control: Force-stop ONLY NATOK brother calls (slots 3 & 4: :101/:102)
# NEVER touches your own :99 (5900) or :100 (5901) calls!
set -u
echo "[OWNER] Stopping NATOK slot 3 (:101) & slot 4 (:102)..."
pkill -f "messenger_browser_profile_3" 2>/dev/null || true
pkill -f "messenger_browser_profile_4" 2>/dev/null || true
pkill -f "siyam_audio_3" 2>/dev/null || true
pkill -f "siyam_audio_4" 2>/dev/null || true
pkill -f "SiyamSink3" 2>/dev/null || true
pkill -f "SiyamSink4" 2>/dev/null || true
pkill -f "Xvfb :101" 2>/dev/null || true
pkill -f "Xvfb :102" 2>/dev/null || true
pkill -f "x11vnc.*5902" 2>/dev/null || true
pkill -f "x11vnc.*5903" 2>/dev/null || true
echo "[DONE] NATOK calls stopped. Your own :99/:100 calls are untouched."
