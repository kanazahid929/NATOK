"""
Siyam Virus — Messenger Web Virtual-Mic Audio & Call Controller (ID 2 / Echo Twin)
-------------------------------------------------------------------------
Features:
  - Live zero-lag master volume (0-400%) with monotonic clean -> overdrive curve
  - Live zero-lag multi-device call echo (eco 1-20) simulating separate IDs/mics
  - Live seamless track swap (main + optional bg layer) without dropping the call
  - Disables Chromium WebRTC AGC/NS/AEC so loudness & echo are never crushed
  - Remote hangup control (`call-0`) supporting popup tabs, embedded UI & iframes

CLI Usage:
  python3 messenger_call_audio2.py login
  python3 messenger_call_audio2.py daemon
  python3 messenger_call_audio2.py play [audio_file] [vol_0_to_400]
  python3 messenger_call_audio2.py stop
  python3 messenger_call_audio2.py vol <0-400>
  python3 messenger_call_audio2.py bgvol <0-400>
  python3 messenger_call_audio2.py eco <1-20>
  python3 messenger_call_audio2.py reload
  python3 messenger_call_audio2.py status
  python3 messenger_call_audio2.py hangup [force]
  python3 messenger_call_audio2.py daemon-stop
"""

import json
import math
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import wave

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROFILE_DIR = os.path.join(BASE_DIR, "messenger_browser_profile_3")
MAIN_RAW_SHARED = os.path.join(BASE_DIR, "call_main_raw.wav")
MAIN_RAW_OWN = os.path.join(BASE_DIR, "call_main_raw_2.wav")
MAIN_RAW = MAIN_RAW_OWN if os.path.exists(MAIN_RAW_OWN) else MAIN_RAW_SHARED
BG_RAW_SHARED = os.path.join(BASE_DIR, "call_bg_raw.wav")
BG_RAW_OWN = os.path.join(BASE_DIR, "call_bg_raw_2.wav")
BG_RAW = BG_RAW_OWN if os.path.exists(BG_RAW_OWN) else BG_RAW_SHARED
STATE_FILE = os.path.join(BASE_DIR, "call_audio_state_3.json")

AUDIO_SOCK = "/tmp/siyam_audio_3.sock"
DAEMON_LOG = "/tmp/siyam_audio_daemon_3.log"
DAEMON_PID_FILE = os.path.join(BASE_DIR, ".msg_audio_daemon_3.pid")
BROWSER_CMD_FILE = "/tmp/siyam_browser_cmd_3.json"
BROWSER_RES_FILE = "/tmp/siyam_browser_res_3.json"

SINK_NAME = "SiyamSink3"
SOURCE_NAME = "SiyamVirtualMic3"
START_URL = "https://www.facebook.com/messages/"

SR = 48000
CHANNELS = 2
BLOCK = 960  # 20ms WebRTC frame size
RING_LEN = SR * 3  # 3.0s ring buffer (~1.15 MB float32)
MAX_VOL = 400
MAX_ECO = 20

# Only update these selectors if Facebook changes call button labels in the future.
LEAVE_CALL_SELECTORS = [
    '[aria-label="Leave call"]',
    '[aria-label="End call"]',
    '[aria-label="Hang up"]',
    '[aria-label="Leave"]',
    '[aria-label="End"]',
    '[role="button"][aria-label*="Leave" i]',
    '[role="button"][aria-label*="End call" i]',
    '[role="button"][aria-label*="Hang up" i]',
    '[title*="Leave call" i]',
    '[title*="End call" i]',
    '[aria-label*="কল কাট" i]',
    '[aria-label*="Leave call" i]',
    '[aria-label*="End call" i]',
    '[aria-label*="Hang up" i]',
    '[aria-label*="Disconnect" i]',
    '[aria-label*="কল কেটে" i]',
    '[aria-label*="কল শেষ" i]',
    '[aria-label*="কল থেকে বের" i]',
    '[data-testid*="end_call" i]',
    '[data-testid*="leave_call" i]',
]

# 20 realistic virtual device profiles:
# (base_delay_ms, jitter_ms, jitter_hz, phase_rad, gain, pan, mic_tone)
ECO_DEVICES = [
    (0.0,    0.0,  0.00, 0.0, 1.00,  0.00, "clean"),
    (74.0,   8.0,  0.21, 0.7, 0.94, -0.38, "mid"),
    (149.0,  11.0, 0.17, 1.9, 0.90,  0.42, "bright"),
    (237.0,  13.0, 0.29, 3.1, 0.87, -0.58, "warm"),
    (329.0,  10.0, 0.14, 0.4, 0.91,  0.25, "bright"),
    (438.0,  15.0, 0.24, 2.5, 0.85,  0.61, "mid"),
    (552.0,  12.0, 0.19, 4.2, 0.84, -0.27, "warm"),
    (679.0,  16.0, 0.27, 1.3, 0.82, -0.68, "bright"),
    (791.0,  14.0, 0.15, 5.1, 0.86,  0.50, "mid"),
    (926.0,  18.0, 0.23, 2.9, 0.80, -0.14, "warm"),
    (1063.0, 15.0, 0.18, 0.9, 0.81,  0.72, "bright"),
    (1198.0, 19.0, 0.26, 3.7, 0.78, -0.45, "mid"),
    (1347.0, 16.0, 0.13, 5.6, 0.79,  0.33, "warm"),
    (1492.0, 20.0, 0.22, 1.6, 0.77, -0.74, "bright"),
    (1649.0, 17.0, 0.16, 4.0, 0.76,  0.18, "mid"),
    (1794.0, 21.0, 0.25, 0.2, 0.75,  0.64, "warm"),
    (1958.0, 18.0, 0.20, 3.3, 0.74, -0.31, "bright"),
    (2121.0, 22.0, 0.14, 5.2, 0.73,  0.47, "mid"),
    (2287.0, 19.0, 0.28, 2.1, 0.72, -0.62, "warm"),
    (2463.0, 23.0, 0.17, 4.7, 0.72,  0.12, "bright"),
]

# Inject before page scripts so Messenger Web cannot crush loudness or echo via AGC/NS/AEC.
RAW_AUDIO_INIT_JS = r"""
(() => {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;
  const orig = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  const rawAudio = {
    echoCancellation: false,
    noiseSuppression: false,
    autoGainControl: false,
    highpassFilter: false,
    typingNoiseDetection: false,
    googEchoCancellation: false,
    googEchoCancellation2: false,
    googDAEchoCancellation: false,
    googAutoGainControl: false,
    googAutoGainControl2: false,
    googNoiseSuppression: false,
    googNoiseSuppression2: false,
    googHighpassFilter: false,
    googTypingNoiseDetection: false,
    googAudioMirroring: false
  };
  navigator.mediaDevices.getUserMedia = async (constraints) => {
    if (constraints && constraints.audio) {
      const base = typeof constraints.audio === "object" ? { ...constraints.audio } : {};
      delete base.optional;
      delete base.mandatory;
      const next = { ...constraints, audio: { ...base, ...rawAudio } };
      if (base.deviceId) next.audio.deviceId = base.deviceId;
      try {
        return await orig(next);
      } catch (_) {
        try {
          return await orig({
            ...constraints,
            audio: {
              ...(base.deviceId ? { deviceId: base.deviceId } : {}),
              echoCancellation: false,
              noiseSuppression: false,
              autoGainControl: false
            }
          });
        } catch (__) {
          return await orig(constraints);
        }
      }
    }
    return orig(constraints);
  };
  if (typeof MediaStreamTrack !== "undefined" && MediaStreamTrack.prototype.applyConstraints) {
    const origApply = MediaStreamTrack.prototype.applyConstraints;
    MediaStreamTrack.prototype.applyConstraints = function (c) {
      if (this.kind === "audio" && c && typeof c === "object") {
        return origApply.call(this, { ...c, ...rawAudio });
      }
      return origApply.call(this, c);
    };
  }
})();
"""


def _safe_int(val, default: int, lo: int, hi: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        n = default
    return max(lo, min(hi, n))


def atomic_write_json(path: str, data: dict):
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def load_state() -> dict:
    default = {
        "mainVol": 200,
        "bgVol": 40,
        "eco": 2,
        "jam": 1,
        "hasBg": os.path.exists(BG_RAW),
        "playing": False,
    }
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                default.update(saved)
    except Exception:
        pass
    default["mainVol"] = _safe_int(default.get("mainVol", 200), 200, 0, MAX_VOL)
    default["bgVol"] = _safe_int(default.get("bgVol", 40), 40, 0, MAX_VOL)
    default["eco"] = _safe_int(default.get("eco", 2), 2, 1, MAX_ECO)
    default["jam"] = _safe_int(default.get("jam", 1), 1, 1, MAX_ECO)
    default["hasBg"] = os.path.exists(BG_RAW)
    default["playing"] = bool(default.get("playing", False))
    return default


def save_state(st: dict):
    try:
        atomic_write_json(STATE_FILE, st)
    except Exception:
        pass


def _run_quiet(cmd: list):
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
    except Exception:
        pass


def lock_pa_volumes():
    """Keep virtual sink/source unmuted at 100% clean unity gain (zero PA clipping)."""
    _run_quiet(["pactl", "set-sink-mute", SINK_NAME, "0"])
    _run_quiet(["pactl", "set-sink-volume", SINK_NAME, "100%"])
    _run_quiet(["pactl", "set-source-mute", SOURCE_NAME, "0"])
    _run_quiet(["pactl", "set-source-volume", SOURCE_NAME, "100%"])
    _run_quiet(["pactl", "set-sink-mute", "SiyamBrowserOut3", "1"])
    sinks_out = subprocess.getoutput("pactl list short sinks 2>/dev/null")
    sink_ids = {p[0] for p in (ln.split() for ln in sinks_out.splitlines()) if len(p) >= 2 and p[1] == SINK_NAME}
    for ln in subprocess.getoutput("pactl list short sink-inputs 2>/dev/null").splitlines():
        ps = ln.split()
        if len(ps) >= 2 and ps[0].isdigit() and ps[1] in sink_ids:
            _run_quiet(["pactl", "set-sink-input-mute", ps[0], "0"])
            _run_quiet(["pactl", "set-sink-input-volume", ps[0], "100%"])
    src_out = subprocess.getoutput("pactl list short sources 2>/dev/null")
    src_ids = {p[0] for p in (ln.split() for ln in src_out.splitlines()) if len(p) >= 2 and p[1] in (SOURCE_NAME, f"{SINK_NAME}.monitor")}
    for ln in subprocess.getoutput("pactl list short source-outputs 2>/dev/null").splitlines():
        ps = ln.split()
        if len(ps) >= 2 and ps[0].isdigit() and ps[1] in src_ids:
            _run_quiet(["pactl", "set-source-output-mute", ps[0], "0"])
            _run_quiet(["pactl", "set-source-output-volume", ps[0], "100%"])


def ensure_virtual_mic():
    """Ensure PulseAudio/PipeWire virtual sink & mic exist (with fallback flags)."""
    subprocess.run(
        "pulseaudio --check >/dev/null 2>&1 || pulseaudio -D --exit-idle-time=-1 >/dev/null 2>&1 || true",
        shell=True,
    )
    sinks = subprocess.getoutput("pactl list short sinks 2>/dev/null")
    if not any(len(p.split()) >= 2 and p.split()[1] == SINK_NAME for p in sinks.splitlines()):
        r = subprocess.run(
            f"pactl load-module module-null-sink sink_name={SINK_NAME} format=s16le rate={SR} channels={CHANNELS} sink_properties=device.description={SINK_NAME}",
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if r.returncode != 0 or SINK_NAME not in subprocess.getoutput("pactl list short sinks 2>/dev/null"):
            subprocess.run(
                f"pactl load-module module-null-sink sink_name={SINK_NAME} sink_properties=device.description={SINK_NAME}",
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    sources = subprocess.getoutput("pactl list short sources 2>/dev/null")
    if not any(len(p.split()) >= 2 and p.split()[1] == SOURCE_NAME for p in sources.splitlines()):
        r = subprocess.run(
            f"pactl load-module module-remap-source master={SINK_NAME}.monitor source_name={SOURCE_NAME} format=s16le rate={SR} channels={CHANNELS} source_properties=device.description={SOURCE_NAME}",
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if r.returncode != 0 or SOURCE_NAME not in subprocess.getoutput("pactl list short sources 2>/dev/null"):
            subprocess.run(
                f"pactl load-module module-remap-source master={SINK_NAME}.monitor source_name={SOURCE_NAME} source_properties=device.description={SOURCE_NAME}",
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

    _sinks_now = subprocess.getoutput("pactl list short sinks 2>/dev/null")
    if not any(len(p.split()) >= 2 and p.split()[1] == "SiyamBrowserOut3" for p in _sinks_now.splitlines()):
        _run_quiet(["pactl", "load-module", "module-null-sink", "sink_name=SiyamBrowserOut3", "sink_properties=device.description=SiyamBrowserOut3"])
    # Isolated ID 2: do NOT override global default sink/source
    lock_pa_volumes()


def is_browser_running() -> bool:
    try:
        r = subprocess.run(
            ["pgrep", "-f", "[m]essenger_browser_profile_2"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return r.returncode == 0
    except Exception:
        return False


def send_daemon(req: dict, timeout: float = 3.0) -> dict:
    if not os.path.exists(AUDIO_SOCK):
        return {"ok": False, "error": "Daemon not running"}
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(AUDIO_SOCK)
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
        lines = buf.decode("utf-8", errors="ignore").strip().splitlines()
        if not lines:
            return {"ok": False, "error": "Empty daemon response"}
        return json.loads(lines[0])
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        try:
            s.close()
        except Exception:
            pass


def ensure_daemon(timeout: float = 4.0) -> dict:
    if send_daemon({"cmd": "ping"}, timeout=0.6).get("ok"):
        return {"ok": True, "started": False}

    try:
        import numpy  # noqa: F401
    except ImportError:
        return {"ok": False, "error": "python3-numpy missing. Run: bash setup_virtual_mic.sh"}

    ensure_virtual_mic()
    logf = open(DAEMON_LOG, "a", encoding="utf-8")
    subprocess.Popen(
        [sys.executable, "-u", os.path.abspath(__file__), "daemon"],
        cwd=BASE_DIR,
        stdout=logf,
        stderr=logf,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    logf.close()

    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.12)
        if send_daemon({"cmd": "ping"}, timeout=0.5).get("ok"):
            return {"ok": True, "started": True}
    return {"ok": False, "error": f"Audio daemon failed to start. Check {DAEMON_LOG}"}


def convert_to_wav(src_path: str, dst_wav: str) -> bool:
    tmp_wav = f"{dst_wav}.tmp.{os.getpid()}.wav"
    cmd = [
        "ffmpeg", "-y", "-i", src_path,
        "-vn", "-ar", str(SR), "-ac", str(CHANNELS),
        "-c:a", "pcm_s16le", tmp_wav,
    ]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode == 0 and os.path.exists(tmp_wav) and os.path.getsize(tmp_wav) > 1000:
        os.replace(tmp_wav, dst_wav)
        return True
    try:
        if os.path.exists(tmp_wav):
            os.remove(tmp_wav)
    except Exception:
        pass
    return False


def vol_to_gain(v: float) -> float:
    v = float(v)
    if v <= 0.0:
        return 0.0
    if v <= 100.0:
        return (v / 100.0) * 2.0
    if v <= 200.0:
        return 2.0 + ((v - 100.0) / 100.0) * 4.0
    return 6.0 + ((v - 200.0) / 200.0) * 39.0


def create_engine_class(np):
    class TrackReader:
        def __init__(self, path: str):
            self.path = path
            self.wf = None
            self.open_file()

        def open_file(self) -> bool:
            self.close()
            if not self.path or not os.path.exists(self.path):
                return False
            try:
                wf = wave.open(self.path, "rb")
                if (
                    wf.getnchannels() != CHANNELS
                    or wf.getframerate() != SR
                    or wf.getsampwidth() != 2
                    or wf.getnframes() <= 0
                ):
                    wf.close()
                    return False
                self.wf = wf
                return True
            except Exception:
                self.close()
                return False

        def rewind(self):
            if self.wf:
                try:
                    self.wf.rewind()
                except Exception:
                    self.open_file()

        def read_block(self, n: int):
            if not self.wf:
                return np.zeros((n, CHANNELS), dtype=np.float32)
            chunks = []
            remain = n
            loops = 0
            while remain > 0 and loops < 4:
                try:
                    raw = self.wf.readframes(remain)
                except Exception:
                    if not self.open_file():
                        break
                    loops += 1
                    continue
                if not raw:
                    self.rewind()
                    loops += 1
                    continue
                got = len(raw) // (CHANNELS * 2)
                if got <= 0:
                    self.rewind()
                    loops += 1
                    continue
                chunks.append(np.frombuffer(raw[: got * CHANNELS * 2], dtype=np.int16))
                remain -= got
            if not chunks:
                return np.zeros((n, CHANNELS), dtype=np.float32)
            flat = np.concatenate(chunks) if len(chunks) > 1 else chunks[0]
            arr = (flat.astype(np.float32) / 32768.0).reshape(-1, CHANNELS)
            if arr.shape[0] < n:
                pad = np.zeros((n - arr.shape[0], CHANNELS), dtype=np.float32)
                arr = np.vstack([arr, pad])
            return arr

        def close(self):
            if self.wf:
                try:
                    self.wf.close()
                except Exception:
                    pass
            self.wf = None

    class AudioEngine:
        def __init__(self):
            st = load_state()
            self.lock = threading.Lock()
            self.running = True
            self.playing = False
            self.fade_mode = "idle"  # idle | fade_in | running | fade_out
            self.main_vol = st["mainVol"]
            self.bg_vol = st["bgVol"]
            self.clean_eco = int(st.get("eco", 1))
            self.eco = int(st.get("jam", 1))
            self.last_vol = float(self.main_vol)
            self.sample_time = 0.0

            self.main_reader = TrackReader(MAIN_RAW)
            self.bg_reader = TrackReader(BG_RAW)

            self.ring = np.zeros((RING_LEN, CHANNELS), dtype=np.float32)
            self.write_pos = 0
            self.tap_prev = np.zeros((MAX_ECO, CHANNELS), dtype=np.float32)
            self.tap_last_delay = np.array([d[0] * (SR / 1000.0) for d in ECO_DEVICES], dtype=np.float64)
            self.arange_block = np.arange(BLOCK, dtype=np.float64)
            self.fade_in_ramp = np.linspace(0.0, 1.0, BLOCK, dtype=np.float32)[:, None]
            self.fade_out_ramp = np.linspace(1.0, 0.0, BLOCK, dtype=np.float32)[:, None]
            self.silence_bytes = np.zeros((BLOCK, CHANNELS), dtype=np.int16).tobytes()
            self.hp_prev_in = np.zeros((CHANNELS,), dtype=np.float32)

            # Precompute constant-power panning weights for mono-compatible spread.
            self.tap_lr = []
            for (_, _, _, _, gain, pan, tone) in ECO_DEVICES:
                ang = (pan + 1.0) * (math.pi * 0.25)
                gl = math.cos(ang) * 1.41421356 * gain
                gr = math.sin(ang) * 1.41421356 * gain
                self.tap_lr.append((np.float32(gl), np.float32(gr), tone))

            self.persist_state()

        def persist_state(self):
            save_state({
                "mainVol": int(self.main_vol),
                "bgVol": int(self.bg_vol),
                "eco": int(getattr(self, "clean_eco", 1)),
                "jam": int(self.eco),
                "hasBg": bool(os.path.exists(BG_RAW)),
                "playing": bool(self.playing),
            })

        def get_status(self) -> dict:
            with self.lock:
                return {
                    "ok": True,
                    "running": True,
                    "playing": bool(self.playing),
                    "mainVol": int(self.main_vol),
                    "bgVol": int(self.bg_vol),
                    "eco": int(getattr(self, "clean_eco", 1)),
                    "jam": int(self.eco),
                    "hasMain": bool(os.path.exists(MAIN_RAW) and self.main_reader.wf is not None),
                    "hasBg": bool(os.path.exists(BG_RAW) and self.bg_reader.wf is not None),
                    "browserRunning": is_browser_running(),
                    "engine": "realtime-numpy-pacat",
                }

        def _init_clean_dsp(self, n_ch):
            # Zero EQ / zero noise-gate: full-band voice + BG sound + 5ms lookahead maximizer
            la = int(float(globals().get("SR", 48000)) * 0.005)
            la = max(16, (la // 16) * 16)
            dsp = {
                "n_ch": n_ch,
                "la": la,
                "la_buf": np.zeros((la, n_ch), dtype=np.float32),
                "agc_g": 3.0,
                "lim_g": 1.0,
            }
            self._clean_dsp = dsp
            return dsp

        def _bq_apply(self, x, ker, st):
            return x

        def _get_clean_dsp(self, n_ch):
            dsp = getattr(self, "_clean_dsp", None)
            if dsp is None or dsp.get("n_ch") != n_ch or "la_buf" not in dsp:
                dsp = self._init_clean_dsp(n_ch)
            return dsp

        def _reset_echo(self):
            self.ring.fill(0.0)
            self.tap_prev.fill(0.0)
            self.hp_prev_in.fill(0.0)
            self.write_pos = 0
            self.tap_last_delay[:] = [d[0] * (SR / 1000.0) for d in ECO_DEVICES]
            self._clean_ring = None
            self._clean_wp = 0
            dsp = getattr(self, "_clean_dsp", None)
            if dsp is not None:
                if "la_buf" in dsp:
                    dsp["la_buf"].fill(0.0)
                dsp["agc_g"] = 3.0
                dsp["lim_g"] = 1.0

        def _apply_clean_eco(self, x):
            return x

        def _prep_clean_voice(self, x):
            return x.astype(np.float32, copy=False)

        def apply_vol_curve(self, x, v_start: float, v_end: float):
            v0 = max(0.0, float(v_start))
            v1 = max(0.0, float(v_end))
            vm = 0.5 * (v0 + v1)
            xf = x.astype(np.float32, copy=False)
            n_blk = xf.shape[0]
            n_ch = xf.shape[1]
            if max(v0, v1) <= 0.0:
                st = getattr(self, "_pro_st", None)
                if st is not None:
                    st["ag"] = 1.0
                    st["pu"].fill(0.0)
                    st["pe"].fill(0.0)
                    st["s1"].fill(0.0)
                    st["s2"].fill(0.0)
                if getattr(self, "_clean_ring", None) is not None:
                    self._clean_ring.fill(0.0)
                    self._clean_wp = 0
                return np.zeros_like(xf, dtype=np.float32)

            sr = float(globals().get("SR", 48000))
            st = getattr(self, "_pro_st", None)
            if st is None or st["n_ch"] != n_ch or st["sr"] != sr:
                ck = 160
                fc = 8500.0
                q = 0.7071
                w = 2.0 * math.pi * fc / sr
                cw, sw = math.cos(w), math.sin(w)
                al = sw / (2.0 * q)
                a0 = 1.0 + al
                b0 = (1.0 - cw) * 0.5 / a0
                b1 = (1.0 - cw) / a0
                b2 = b0
                a1 = -2.0 * cw / a0
                a2 = (1.0 - al) / a0
                h = np.zeros(ck, dtype=np.float32)
                z1 = z2 = 0.0
                for i in range(ck):
                    x0 = 1.0 if i == 0 else 0.0
                    y0 = b0 * x0 + z1
                    z1 = b1 * x0 - a1 * y0 + z2
                    z2 = b2 * x0 - a2 * y0
                    h[i] = y0
                idx = np.arange(ck)[:, None] - np.arange(ck)[None, :]
                M = np.where(idx >= 0, h[np.maximum(idx, 0)], 0.0).astype(np.float32)
                s1_v = np.zeros(ck, dtype=np.float32)
                s2_v = np.zeros(ck, dtype=np.float32)
                for iz1, iz2, arr in ((1.0, 0.0, s1_v), (0.0, 1.0, s2_v)):
                    z1, z2 = iz1, iz2
                    for i in range(ck):
                        y0 = z1
                        z1 = -a1 * y0 + z2
                        z2 = -a2 * y0
                        arr[i] = y0
                B1 = np.zeros(ck, dtype=np.float32)
                B2 = np.zeros(ck, dtype=np.float32)
                for j in range(ck):
                    z1 = z2 = 0.0
                    for i in range(j, ck):
                        x0 = 1.0 if i == j else 0.0
                        y0 = b0 * x0 + z1
                        z1 = b1 * x0 - a1 * y0 + z2
                        z2 = b2 * x0 - a2 * y0
                    B1[j] = z1
                    B2[j] = z2
                A = np.zeros((2, 2), dtype=np.float32)
                for col, (iz1, iz2) in enumerate(((1.0, 0.0), (0.0, 1.0))):
                    z1, z2 = iz1, iz2
                    for i in range(ck):
                        y0 = z1
                        z1 = -a1 * y0 + z2
                        z2 = -a2 * y0
                    A[0, col] = z1
                    A[1, col] = z2
                st = {
                    "n_ch": n_ch,
                    "sr": sr,
                    "ker": (M, s1_v[:, None], s2_v[:, None], A, B1, B2),
                    "s1": np.zeros((2, n_ch), dtype=np.float32),
                    "s2": np.zeros((2, n_ch), dtype=np.float32),
                    "pu": np.zeros((1, n_ch), dtype=np.float32),
                    "pe": np.zeros((1, n_ch), dtype=np.float32),
                    "ag": 1.0,
                }
                self._pro_st = st

            def _lpf(sig_in, state):
                M, s1_v, s2_v, A, B1, B2 = st["ker"]
                ck = M.shape[0]
                res = np.empty_like(sig_in, dtype=np.float32)
                z1, z2 = state[0:1, :], state[1:2, :]
                for pos in range(0, sig_in.shape[0], ck):
                    seg = sig_in[pos:pos + ck]
                    k = seg.shape[0]
                    if k == ck:
                        y = M @ seg + s1_v * z1 + s2_v * z2
                        nz1 = A[0, 0] * z1 + A[0, 1] * z2 + B1 @ seg
                        nz2 = A[1, 0] * z1 + A[1, 1] * z2 + B2 @ seg
                    else:
                        y = M[:k, :k] @ seg + s1_v[:k] * z1 + s2_v[:k] * z2
                        nz1, nz2 = z1, z2
                    res[pos:pos + k] = y
                    z1, z2 = nz1, nz2
                state[0] = z1[0]
                state[1] = z2[0]
                return res

            def _sat4x(a_p, b_p, knee, hard):
                head = hard - knee
                def _sh(z):
                    az = np.abs(z)
                    return np.where(az <= knee, z, np.sign(z) * (knee + head * np.tanh(np.maximum(az - knee, 0.0) / head)))
                m1 = 0.75 * a_p + 0.25 * b_p
                m2 = 0.50 * a_p + 0.50 * b_p
                m3 = 0.25 * a_p + 0.75 * b_p
                return (0.25 * (_sh(m1) + _sh(m2) + _sh(m3) + _sh(b_p))).astype(np.float32)

            if vm <= 100.0:
                f = vm / 100.0
                t_rms, min_g, max_g, knee = 0.62 * f, f, max(f, 30.0 * f), 0.90
            elif vm <= 200.0:
                u = (vm - 100.0) / 100.0
                t_rms, min_g, max_g, knee = 0.62 + 0.14 * u, 1.00 + 0.18 * u, 30.0 + 18.0 * u, 0.86
            elif vm <= 300.0:
                u = (vm - 200.0) / 100.0
                t_rms, min_g, max_g, knee = 0.76 + 0.12 * u, 1.18 + 0.26 * u, 48.0 + 22.0 * u, 0.80
            else:
                u = min(1.0, (vm - 300.0) / 100.0)
                t_rms, min_g, max_g, knee = 0.88 + 0.10 * u, 1.44 + 0.40 * u, 70.0 + 26.0 * u, 0.72

            blk_rms = float(np.sqrt(np.mean(xf * xf)) + 1e-9)
            ag = float(st["ag"])
            if blk_rms > 0.005:
                des = min(max_g, max(min_g, t_rms / blk_rms))
                ag_n = ag + (0.28 if des < ag else 0.10) * (des - ag)
            else:
                ag_n = ag
            g_ramp = np.linspace(ag, ag_n, n_blk, dtype=np.float32)[:, None]
            if abs(v1 - v0) > 0.01:
                g_ramp *= np.linspace(v0 / max(vm, 1e-6), v1 / max(vm, 1e-6), n_blk, dtype=np.float32)[:, None]
            st["ag"] = ag_n
            u_sig = xf * g_ramp

            u_ext = np.vstack((st["pu"], u_sig))
            st["pu"] = u_sig[-1:].copy()
            sat = _sat4x(u_ext[:-1], u_ext[1:], np.float32(knee), np.float32(0.968))
            sat = _lpf(sat, st["s1"])
            sat = np.clip(sat, -0.965, 0.965).astype(np.float32)

            eco_n = int(getattr(self, "clean_eco", 1) or 1)
            if int(getattr(self, "eco", 1) or 1) > 1:
                eco_n = 1
            if eco_n <= 1 or n_ch < 2:
                if getattr(self, "_clean_ring", None) is not None:
                    self._clean_ring = None
                    self._clean_wp = 0
                st["pe"].fill(0.0)
                st["s2"].fill(0.0)
                return sat

            rl = int(sr * 3.0)
            ring = getattr(self, "_clean_ring", None)
            if ring is None or ring.shape[0] != rl or ring.shape[1] != n_ch:
                ring = np.zeros((rl, n_ch), dtype=np.float32)
                self._clean_ring = ring
                self._clean_wp = 0
            wp = int(self._clean_wp)
            end = wp + n_blk
            if end <= rl:
                ring[wp:end] = sat
            else:
                p1 = rl - wp
                ring[wp:] = sat[:p1]
                ring[:n_blk - p1] = sat[p1:]

            def _tap(d_ms):
                ds = max(int(sr * 0.105), min(rl - n_blk - 4, int(sr * d_ms / 1000.0)))
                si = (wp - ds) % rl
                if si + n_blk <= rl:
                    return ring[si:si + n_blk]
                p1 = rl - si
                return np.concatenate((ring[si:], ring[:n_blk - p1]), axis=0)

            mv = 0.5 * (sat[:, 0] + sat[:, 1])
            mx = np.empty_like(sat, dtype=np.float32)
            c = np.float32(0.14)
            cg = np.float32(0.57)
            if eco_n == 2:
                t1 = _tap(170.0)
                tm1 = 0.5 * (t1[:, 0] + t1[:, 1])
                mx[:, 0] = mv + tm1 * np.float32(0.88)
                mx[:, 1] = mv * np.float32(0.92) + tm1
                self._clean_wp = end % rl
                e_ext = np.vstack((st["pe"], mx))
                st["pe"] = mx[-1:].copy()
                st["s2"].fill(0.0)
                out = _sat4x(e_ext[:-1], e_ext[1:], np.float32(0.86), np.float32(0.962))
                return np.clip(out, -0.965, 0.965).astype(np.float32)
            elif eco_n == 3:
                t1 = _tap(160.0)
                tm1 = 0.5 * (t1[:, 0] + t1[:, 1])
                t2 = _tap(320.0)
                tm2 = 0.5 * (t2[:, 0] + t2[:, 1])
                mx[:, 0] = mv + tm1 * np.float32(0.82) + tm2 * np.float32(0.78)
                mx[:, 1] = mv * np.float32(0.92) + tm1 * np.float32(0.95) + tm2 * np.float32(0.78)
                mk_e = np.float32(1.08)
            else:
                mx[:, 0] = mv
                mx[:, 1] = mv * np.float32(0.94)
                step_ms = 148.0 if eco_n <= 6 else (132.0 if eco_n <= 12 else 118.0)
                for k in range(1, eco_n):
                    tk = _tap(k * step_ms)
                    tmk = 0.5 * (tk[:, 0] + tk[:, 1])
                    gn = np.float32(max(0.55, 0.90 - 0.018 * (k - 1)))
                    if k % 2 == 1:
                        mx[:, 0] += tmk * (np.float32(0.76) * gn)
                        mx[:, 1] += tmk * gn
                    else:
                        mx[:, 0] += tmk * gn
                        mx[:, 1] += tmk * (np.float32(0.76) * gn)
                mx *= np.float32(1.0 / math.sqrt(1.0 + 0.10 * (eco_n - 1)))
                mk_e = np.float32(1.12 if eco_n <= 6 else (1.20 if eco_n <= 12 else 1.28))
            self._clean_wp = end % rl

            e_ext = np.vstack((st["pe"], mx))
            st["pe"] = mx[-1:].copy()
            out = _sat4x(e_ext[:-1] * mk_e, e_ext[1:] * mk_e, np.float32(0.84), np.float32(0.962))
            out = _lpf(out, st["s2"])
            return np.clip(out, -0.965, 0.965).astype(np.float32)



        def next_pcm_bytes(self) -> bytes:
            with self.lock:
                playing = self.playing
                fade_mode = self.fade_mode
                target_vol = float(self.main_vol)
                bg_vol = float(self.bg_vol)
                eco = int(self.eco)

                if not playing and fade_mode == "idle":
                    self.last_vol = target_vol
                    return self.silence_bytes

                main_dry = self.main_reader.read_block(BLOCK)
                has_bg = self.bg_reader.wf is not None and bg_vol > 0.0
                bg_dry = (
                    self.bg_reader.read_block(BLOCK) * np.float32(bg_vol / 100.0)
                    if has_bg
                    else None
                )
                dry = (main_dry + bg_dry) if has_bg else main_dry

                wpos = self.write_pos
                end_pos = wpos + BLOCK
                if end_pos <= RING_LEN:
                    self.ring[wpos:end_pos] = dry
                else:
                    first = RING_LEN - wpos
                    self.ring[wpos:] = dry[:first]
                    self.ring[: BLOCK - first] = dry[first:]

                if eco <= 1:
                    mixed = dry
                else:
                    mixed = dry.copy()
                    t_now = self.sample_time
                    for i in range(1, eco):
                        base_ms, jit_ms, jit_hz, phase, _, _, _ = ECO_DEVICES[i]
                        gl, gr, tone = self.tap_lr[i]
                        d_start = self.tap_last_delay[i]
                        d_end = (
                            base_ms + jit_ms * math.sin(2.0 * math.pi * jit_hz * t_now + phase)
                        ) * (SR / 1000.0)
                        d_end = max(0.0, min(float(RING_LEN - BLOCK - 2), d_end))
                        self.tap_last_delay[i] = d_end

                        delays = np.linspace(d_start, d_end, BLOCK, dtype=np.float64)
                        pos = (wpos + self.arange_block - delays) % RING_LEN
                        i0 = pos.astype(np.int32)
                        frac = (pos - i0).astype(np.float32)[:, None]
                        i1 = (i0 + 1) % RING_LEN
                        sig = self.ring[i0] * (1.0 - frac) + self.ring[i1] * frac

                        shifted = np.empty_like(sig)
                        shifted[0] = self.tap_prev[i]
                        shifted[1:] = sig[:-1]
                        self.tap_prev[i] = sig[-1]
                        if tone == "warm":
                            sig = 0.65 * sig + 0.35 * shifted
                        elif tone == "bright":
                            sig = 1.18 * sig - 0.18 * shifted
                        elif tone == "mid":
                            sig = 1.00 * sig - 0.12 * shifted

                        sig[:, 0] *= gl
                        sig[:, 1] *= gr
                        mixed += sig

                    # Natural density scaling: more devices feel thicker without collapsing.
                    scale = np.float32(1.0 / math.sqrt(1.0 + 0.25 * (eco - 1)))
                    mixed *= scale

                self.write_pos = end_pos % RING_LEN
                self.sample_time += BLOCK / float(SR)

                if eco <= 1:
                    clean_v = self._prep_clean_voice(main_dry)
                    if has_bg:
                        clean_v = clean_v + bg_dry
                    clean_v = self._apply_clean_eco(clean_v)
                else:
                    clean_v = self._prep_clean_voice(mixed)
                out = self.apply_vol_curve(clean_v, self.last_vol, target_vol)
                self.last_vol = target_vol

                if fade_mode == "fade_in":
                    out *= self.fade_in_ramp
                    self.fade_mode = "running"
                elif fade_mode == "fade_out":
                    out *= self.fade_out_ramp
                    self.fade_mode = "idle"
                    self.main_reader.rewind()
                    self.bg_reader.rewind()
                    self._reset_echo()

            return (np.clip(out, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()

        def handle_cmd(self, req: dict) -> dict:
            cmd = str(req.get("cmd", "")).lower()
            if cmd == "ping":
                return {"ok": True}
            if cmd == "status":
                return self.get_status()
            if cmd == "play":
                with self.lock:
                    if self.main_reader.wf is None:
                        self.main_reader.open_file()
                    if self.main_reader.wf is None:
                        return {"ok": False, "error": "Main audio not set (use live or call set)"}
                    if self.bg_reader.wf is None and os.path.exists(BG_RAW):
                        self.bg_reader.open_file()
                    if not self.playing:
                        self.playing = True
                        self.fade_mode = "fade_in"
                    self.persist_state()
                return self.get_status()
            if cmd == "stop":
                with self.lock:
                    if self.playing:
                        self.playing = False
                        self.fade_mode = "fade_out"
                    else:
                        self.fade_mode = "idle"
                        self._reset_echo()
                    self.persist_state()
                return self.get_status()
            if cmd == "vol":
                try:
                    val = max(0, min(MAX_VOL, int(req.get("val"))))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "Volume must be a whole number (0-400)"}
                with self.lock:
                    self.main_vol = val
                    self.persist_state()
                return self.get_status()
            if cmd == "bgvol":
                try:
                    val = max(0, min(MAX_VOL, int(req.get("val"))))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "BG volume must be a whole number (0-400)"}
                with self.lock:
                    self.bg_vol = val
                    self.persist_state()
                return self.get_status()
            if cmd == "eco":
                try:
                    val = max(1, min(MAX_ECO, int(req.get("val"))))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "Eco must be a whole number (1-20)"}
                with self.lock:
                    self.clean_eco = val
                    if self.clean_eco > 1:
                        self.eco = 1
                    self.persist_state()
                return self.get_status()
            elif cmd == "jam":
                try:
                    val = max(1, min(MAX_ECO, int(req.get("val"))))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "Eco must be a whole number (1-20)"}
                with self.lock:
                    self.eco = val
                    if self.eco > 1:
                        self.clean_eco = 1
                    self.persist_state()
                return self.get_status()
            if cmd == "reload":
                with self.lock:
                    self.main_reader.open_file()
                    self.bg_reader.open_file()
                    self._reset_echo()
                    if self.playing and self.main_reader.wf is not None:
                        self.fade_mode = "fade_in"
                    self.persist_state()
                return self.get_status()
            if cmd == "shutdown":
                with self.lock:
                    self.playing = False
                    self.running = False
                    self.persist_state()
                return {"ok": True, "shutdown": True}
            return {"ok": False, "error": f"Unknown command: {cmd}"}

    return AudioEngine


def run_daemon():
    try:
        import numpy as np
    except ImportError:
        print("ERROR: python3-numpy not installed. Run: bash setup_virtual_mic.sh", flush=True)
        sys.exit(1)

    if send_daemon({"cmd": "ping"}, timeout=0.5).get("ok"):
        print("Audio daemon already running.", flush=True)
        return

    if os.path.exists(AUDIO_SOCK):
        try:
            os.remove(AUDIO_SOCK)
        except Exception:
            pass

    ensure_virtual_mic()
    AudioEngine = create_engine_class(np)
    engine = AudioEngine()

    def start_pacat():
        env = os.environ.copy()
        env["PULSE_SINK"] = SINK_NAME
        env["PULSE_SOURCE"] = SOURCE_NAME
        return subprocess.Popen(
            [
                "pacat", "--playback", "--raw",
                f"--device={SINK_NAME}",
                "--format=s16le",
                f"--rate={SR}",
                f"--channels={CHANNELS}",
                "--latency-msec=60",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )

    def pa_watchdog():
        while engine.running:
            time.sleep(5.0)
            if not engine.running:
                break
            lock_pa_volumes()

    def audio_loop():
        proc = None
        while engine.running:
            try:
                if proc is None or proc.poll() is not None or proc.stdin is None:
                    lock_pa_volumes()
                    proc = start_pacat()
                pcm = engine.next_pcm_bytes()
                proc.stdin.write(pcm)
                proc.stdin.flush()
            except (BrokenPipeError, OSError):
                try:
                    if proc:
                        proc.terminate()
                except Exception:
                    pass
                proc = None
                time.sleep(0.1)
            except Exception as e:
                print(f"[audio_loop] {e}", flush=True)
                time.sleep(0.1)
        if proc:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    with open(DAEMON_PID_FILE, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))

    def on_signal(signum, frame):
        engine.running = False

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(AUDIO_SOCK)
    os.chmod(AUDIO_SOCK, 0o600)
    server.listen(16)
    server.settimeout(0.5)

    threading.Thread(target=pa_watchdog, daemon=True).start()
    ath = threading.Thread(target=audio_loop, daemon=True)
    ath.start()

    print(f"Audio daemon started (PID={os.getpid()}, sock={AUDIO_SOCK})", flush=True)
    try:
        while engine.running:
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(2.0)
                buf = b""
                while b"\n" not in buf and len(buf) < 16384:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                lines = buf.decode("utf-8", errors="ignore").strip().splitlines()
                if lines:
                    req = json.loads(lines[0])
                    res = engine.handle_cmd(req)
                else:
                    res = {"ok": False, "error": "Empty request"}
                conn.sendall((json.dumps(res) + "\n").encode("utf-8"))
            except Exception as e:
                try:
                    conn.sendall((json.dumps({"ok": False, "error": str(e)}) + "\n").encode("utf-8"))
                except Exception:
                    pass
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
    finally:
        engine.running = False
        try:
            server.close()
        except Exception:
            pass
        for fp in (AUDIO_SOCK, DAEMON_PID_FILE):
            try:
                if os.path.exists(fp):
                    os.remove(fp)
            except Exception:
                pass
        engine.main_reader.close()
        engine.bg_reader.close()
        ath.join(timeout=2.0)
        print("Audio daemon stopped.", flush=True)


def is_call_page(page) -> bool:
    try:
        url = (page.url or "").lower()
        title = (page.title() or "").lower()
    except Exception:
        return False
    if any(k in url for k in ("groupcall", "/call/", "rtc", "videocall")):
        return True
    if "facebook.com/messages" not in url and "call" in title:
        return True
    return False


def _click_leave_button(target) -> str:
    for sel in LEAVE_CALL_SELECTORS:
        try:
            loc = target.locator(sel).first
            if loc.count() > 0 and loc.is_visible(timeout=400):
                loc.click(timeout=1500)
                return sel
        except Exception:
            continue
    return ""


def do_hangup(ctx, force: bool = False) -> dict:
    hung_up = False
    method = "none"
    detail = ""
    closed_tabs = 0
    try:
        pages = [x for x in list(ctx.pages) if not x.is_closed()]
    except Exception:
        pages = []
    if not pages:
        return {"ok": False, "hung_up": False, "method": "none", "detail": "no_pages", "closed_tabs": 0}
    def _is_gc(pg):
        try:
            u = str(getattr(pg, "url", "") or "").lower()
            return bool(is_call_page(pg) or "groupcall" in u or "/call/" in u or "room:" in u)
        except Exception:
            return False
    call_pages = [x for x in pages if _is_gc(x)]
    targets = call_pages if call_pages else pages
    js_find = r"""() => {
      const vh = window.innerHeight || 720;
      const vw = window.innerWidth || 1280;
      const bs = Array.from(document.querySelectorAll('[role=button], button, a[role=button]'));
      const bad = /mute|unmute|mic|camera|video|screen|share|chat|people|participant|setting|audio|speaker|more|react|raise/i;
      const good = /leave call|end call|hang ?up|disconnect|কল (কেটে|শেষ|থেকে বের|কাট)|^leave$|^end$/i;
      for (const b of bs) {
        const l = (b.getAttribute('aria-label') || b.getAttribute('title') || b.innerText || '').trim();
        if (!l || bad.test(l)) continue;
        if (good.test(l)) {
          const r = b.getBoundingClientRect();
          if (r.width >= 16 && r.height >= 16 && r.right > 0 && r.bottom > 0 && r.left < vw && r.top < vh) {
            return {x: r.left + r.width / 2, y: r.top + r.height / 2, label: 'label:' + l.slice(0, 40)};
          }
        }
      }
      for (const b of bs) {
        const r = b.getBoundingClientRect();
        if (r.width < 26 || r.width > 110 || r.height < 26 || r.height > 110 || r.top < vh * 0.42) continue;
        const cs = getComputedStyle(b);
        const bg = cs.backgroundColor || '';
        const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (m && +m[1] > 165 && +m[2] < 100 && +m[3] < 100) {
          return {x: r.left + r.width / 2, y: r.top + r.height / 2, label: 'red_btn'};
        }
        const sv = b.querySelector('svg');
        if (sv) {
          const sb = getComputedStyle(sv).fill || '';
          const sm = sb.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
          if (sm && +sm[1] > 165 && +sm[2] < 100 && +sm[3] < 100 && r.top > vh * 0.65) {
            return {x: r.left + r.width / 2, y: r.top + r.height / 2, label: 'red_svg'};
          }
        }
      }
      return null;
    }"""
    js_confirm = """() => {
      const bs = Array.from(document.querySelectorAll('[role=dialog] [role=button], [role=dialog] button, [role=button], button'));
      for (const b of bs) {
        const l = (b.getAttribute('aria-label') || b.getAttribute('title') || b.innerText || '').trim();
        if (/^(leave call|end call|end call for everyone|leave|কল কাটুন|বের হন)$/i.test(l)) {
          const r = b.getBoundingClientRect();
          if (r.width >= 20 && r.height >= 16) return {x: r.left + r.width / 2, y: r.top + r.height / 2, label: 'confirm:' + l};
        }
      }
      return null;
    }"""
    js_ended = """() => {
      const t = (document.body && document.body.innerText || '').toLowerCase();
      return /you left the call|call ended|rejoin|কল শেষ|আপনি কল থেকে বের/.test(t);
    }"""
    def _mouse_click_xy(pg, x, y):
        pg.mouse.move(float(x), float(y), steps=8)
        time.sleep(0.12)
        pg.mouse.down()
        time.sleep(0.08)
        pg.mouse.up()
    for p in targets:
        if hung_up:
            break
        try:
            if p.is_closed():
                continue
            p.bring_to_front()
            time.sleep(0.4)
        except Exception:
            pass
        try:
            vp = p.viewport_size or {"width": 1280, "height": 720}
            vw, vh = float(vp.get("width", 1280)), float(vp.get("height", 720))
        except Exception:
            vw, vh = 1280.0, 720.0
        started_gc = _is_gc(p)
        clicked_once = False
        for attempt in range(6):
            try:
                if p.is_closed():
                    hung_up = True
                    method = "mouse_click" if clicked_once else "tab_closed"
                    detail = f"closed_attempt_{attempt}"
                    break
                if clicked_once and p.evaluate(js_ended):
                    hung_up = True
                    method = "mouse_click"
                    detail = f"verified_ended_attempt_{attempt}"
                    break
            except Exception:
                pass
            try:
                p.mouse.move(vw * 0.5, vh * 0.42, steps=6)
                time.sleep(0.15)
                if attempt >= 1:
                    p.mouse.click(vw * 0.5, vh * 0.25)
                    time.sleep(0.25)
                p.mouse.move(vw * 0.5, vh * 0.86, steps=8)
                time.sleep(0.35)
                p.mouse.move(vw * (0.38 if attempt % 2 == 0 else 0.62), vh * 0.88, steps=6)
                time.sleep(0.35)
            except Exception:
                pass
            hit = None
            try:
                hit = p.evaluate(js_find)
            except Exception:
                hit = None
            if hit:
                try:
                    _mouse_click_xy(p, hit["x"], hit["y"])
                    clicked_once = True
                    detail = str(hit.get("label", "mouse"))
                    time.sleep(0.7)
                    try:
                        cf = p.evaluate(js_confirm)
                        if cf:
                            _mouse_click_xy(p, cf["x"], cf["y"])
                            detail += "+" + str(cf.get("label", "confirm"))
                            time.sleep(0.7)
                    except Exception:
                        pass
                    if p.is_closed():
                        hung_up = True
                        method = "mouse_click"
                        break
                    try:
                        u_now = str(getattr(p, "url", "") or "").lower()
                        if p.evaluate(js_ended) or (started_gc and "groupcall" not in u_now and "room:" not in u_now and not _is_gc(p)):
                            hung_up = True
                            method = "mouse_click"
                            break
                        if not p.evaluate(js_find):
                            time.sleep(0.6)
                            if p.is_closed() or not p.evaluate(js_find):
                                hung_up = True
                                method = "mouse_click"
                                break
                    except Exception:
                        pass
                except Exception as ex:
                    detail = str(ex)[:60]
            if not hung_up:
                frames = [p]
                try:
                    frames.extend(list(p.frames))
                except Exception:
                    pass
                for fr in frames:
                    for sel in LEAVE_CALL_SELECTORS:
                        try:
                            loc = fr.locator(sel).first
                            if loc.count() > 0 and loc.is_visible():
                                box = loc.bounding_box()
                                if box and box["width"] >= 12 and box["height"] >= 12:
                                    _mouse_click_xy(p, box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0)
                                else:
                                    loc.click(timeout=1500, force=True)
                                clicked_once = True
                                detail = "sel:" + sel[:30]
                                time.sleep(0.8)
                                if p.is_closed() or (not _is_gc(p)):
                                    hung_up = True
                                    method = "mouse_selector"
                                    break
                                try:
                                    cf = p.evaluate(js_confirm)
                                    if cf:
                                        _mouse_click_xy(p, cf["x"], cf["y"])
                                        time.sleep(0.6)
                                    if p.is_closed() or p.evaluate(js_ended) or not p.evaluate(js_find):
                                        hung_up = True
                                        method = "mouse_selector"
                                        break
                                except Exception:
                                    pass
                        except Exception:
                            continue
                    if hung_up:
                        break
        if not hung_up and _is_gc(p):
            try:
                alive = [x for x in list(ctx.pages) if not x.is_closed()]
                if len(alive) > 1 and (force or clicked_once or len(call_pages) >= 1):
                    p.close()
                    closed_tabs += 1
                    hung_up = True
                    method = "mouse_then_tab_close" if clicked_once else "tab_close_fallback"
                    if not detail:
                        detail = "closed_call_tab"
            except Exception as ex:
                detail = "close_err:" + str(ex)[:50]
    if not hung_up and not detail:
        detail = "tabs=" + str([str(getattr(x, "url", ""))[:60] for x in pages])
    return {
        "ok": hung_up,
        "hung_up": hung_up,
        "method": method,
        "detail": detail,
        "closed_tabs": closed_tabs,
    }


def open_messenger_browser(display: str = ":101"):
    """Opens persistent Playwright Chromium bound to SiyamVirtualMic."""
    from playwright.sync_api import sync_playwright

    ensure_virtual_mic()
    os.makedirs(PROFILE_DIR, exist_ok=True)
    env = os.environ.copy()
    env["DISPLAY"] = display
    env["PULSE_SINK"] = "SiyamBrowserOut3"
    env["PULSE_SOURCE"] = SOURCE_NAME

    last_cmd_id = None
    if os.path.exists(BROWSER_CMD_FILE):
        try:
            with open(BROWSER_CMD_FILE, "r", encoding="utf-8") as f:
                old = json.load(f)
            last_cmd_id = old.get("id")
        except Exception:
            pass

    print(f"Launching Messenger Web Chromium on DISPLAY={display} with PULSE_SOURCE={SOURCE_NAME} ...", flush=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=PROFILE_DIR,
            headless=False,
            env=env,
            args=[
                "--mute-audio",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--use-fake-ui-for-media-stream",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-features=WebRtcAllowInputVolumeAdjustment",
                "--disable-blink-features=AutomationControlled",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-backgrounding-occluded-windows",
                "--disable-gpu",
                "--disable-gpu-compositing",
                "--disable-software-rasterizer",
                "--disable-extensions",
                "--disable-smooth-scrolling",
                "--disable-sync",
                "--disable-translate",
                "--no-first-run",
                "--window-size=1280,720",
            ],
            permissions=["microphone"],
        )
        ctx.add_init_script(RAW_AUDIO_INIT_JS)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(START_URL, wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            print(f"Initial navigation warning: {e}", flush=True)
        print(f"Messenger Web opened at {START_URL}! Connect via VNC (127.0.0.1:5902 via SSH tunnel).", flush=True)

        try:
            while True:
                time.sleep(0.4)
                if not os.path.exists(BROWSER_CMD_FILE):
                    continue
                try:
                    with open(BROWSER_CMD_FILE, "r", encoding="utf-8") as f:
                        cmd = json.load(f)
                except Exception:
                    continue
                cid = cmd.get("id")
                if not cid or cid == last_cmd_id:
                    continue
                last_cmd_id = cid
                if cmd.get("action") == "hangup":
                    res = do_hangup(ctx, force=bool(cmd.get("force", False)))
                    res["id"] = cid
                    atomic_write_json(BROWSER_RES_FILE, res)
                    print(f"[browser_cmd] hangup -> {res}", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                ctx.close()
            except Exception:
                pass


def cli_hangup(force: bool = False) -> dict:
    if send_daemon({"cmd": "ping"}, timeout=28.0).get("ok"):
        send_daemon({"cmd": "stop"}, timeout=28.0)
    if not is_browser_running():
        return {"ok": False, "hung_up": False, "audio_stopped": True, "error": "Browser is not running"}

    req_id = f"hu_{int(time.time() * 1000)}_{os.getpid()}"
    atomic_write_json(
        BROWSER_CMD_FILE,
        {"id": req_id, "action": "hangup", "force": force, "ts": time.time()},
    )
    deadline = time.time() + 8.0
    while time.time() < deadline:
        time.sleep(0.2)
        if os.path.exists(BROWSER_RES_FILE):
            try:
                with open(BROWSER_RES_FILE, "r", encoding="utf-8") as f:
                    res = json.load(f)
                if res.get("id") == req_id:
                    res["audio_stopped"] = True
                    return res
            except Exception:
                pass
    return {
        "ok": False,
        "hung_up": False,
        "audio_stopped": True,
        "error": "Browser hangup timed out (button not detected)",
    }


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)

    action = sys.argv[1].lower()
    if action == "login":
        ensure_daemon()
        open_messenger_browser(os.environ.get("DISPLAY", ":101"))
        return

    if action == "daemon":
        run_daemon()
        return

    if action == "daemon-stop":
        print(json.dumps(send_daemon({"cmd": "shutdown"}, timeout=2.0)))
        return

    if action == "hangup":
        force = len(sys.argv) >= 3 and sys.argv[2].lower() in ("force", "hard", "-f")
        print(json.dumps(cli_hangup(force=force)))
        return

    if action == "status":
        res = send_daemon({"cmd": "status"}, timeout=1.0)
        if not res.get("ok"):
            st = load_state()
            res = {
                "ok": True,
                "running": False,
                "playing": False,
                "mainVol": st["mainVol"],
                "bgVol": st["bgVol"],
                "eco": st["eco"],
                "jam": st.get("jam", 1),
                "hasMain": os.path.exists(MAIN_RAW),
                "hasBg": os.path.exists(BG_RAW),
                "browserRunning": is_browser_running(),
                "engine": "stopped",
            }
        print(json.dumps(res))
        return

    if action == "stop":
        if send_daemon({"cmd": "ping"}, timeout=0.5).get("ok"):
            print(json.dumps(send_daemon({"cmd": "stop"}, timeout=2.0)))
        else:
            st = load_state()
            st["playing"] = False
            save_state(st)
            print(json.dumps({"ok": True, "playing": False, "running": False, **st}))
        return

    if action == "play":
        dres = ensure_daemon()
        if not dres.get("ok"):
            print(json.dumps(dres))
            sys.exit(1)
        if len(sys.argv) >= 3 and sys.argv[2] and not sys.argv[2].isdigit():
            src = os.path.abspath(sys.argv[2])
            if not os.path.exists(src):
                print(json.dumps({"ok": False, "error": f"File not found: {src}"}))
                sys.exit(1)
            if src != os.path.abspath(MAIN_RAW):
                if not convert_to_wav(src, MAIN_RAW):
                    print(json.dumps({"ok": False, "error": "ffmpeg failed to convert audio"}))
                    sys.exit(1)
                send_daemon({"cmd": "reload"}, timeout=3.0)
            if len(sys.argv) >= 4:
                try:
                    send_daemon({"cmd": "vol", "val": int(sys.argv[3])}, timeout=2.0)
                except ValueError:
                    pass
        elif len(sys.argv) >= 3 and sys.argv[2].isdigit():
            send_daemon({"cmd": "vol", "val": int(sys.argv[2])}, timeout=2.0)
        res = send_daemon({"cmd": "play"}, timeout=3.0)
        print(json.dumps(res))
        if not res.get("ok"):
            sys.exit(1)
        return

    if action in ("vol", "bgvol", "eco", "jam"):
        if len(sys.argv) < 3:
            print(json.dumps({"ok": False, "error": f"Missing value for {action}"}))
            sys.exit(1)
        try:
            val = int(sys.argv[2])
        except ValueError:
            print(json.dumps({"ok": False, "error": "Value must be a whole number"}))
            sys.exit(1)
        if send_daemon({"cmd": "ping"}, timeout=0.5).get("ok"):
            print(json.dumps(send_daemon({"cmd": action, "val": val}, timeout=2.0)))
        else:
            st = load_state()
            if action == "vol":
                st["mainVol"] = max(0, min(MAX_VOL, val))
            elif action == "bgvol":
                st["bgVol"] = max(0, min(MAX_VOL, val))
            else:
                if action == "jam":
                    st["jam"] = max(1, min(MAX_ECO, val))
                    if st["jam"] > 1:
                        st["eco"] = 1
                else:
                    st["eco"] = max(1, min(MAX_ECO, val))
                    if st["eco"] > 1:
                        st["jam"] = 1
            save_state(st)
            print(json.dumps({"ok": True, "running": False, **st}))
        return

    if action == "reload":
        if send_daemon({"cmd": "ping"}, timeout=0.5).get("ok"):
            print(json.dumps(send_daemon({"cmd": "reload"}, timeout=3.0)))
        else:
            print(json.dumps({"ok": True, "running": False, "reloaded": False}))
        return

    print(__doc__)


if __name__ == "__main__":
    main()
