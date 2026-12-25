"use strict";

const fs = require("fs");
const path = require("path");
const axios = require("axios");
const { execFile } = require("child_process");

const CANDIDATE_ROOT = path.resolve(__dirname, "..", "..");
const ROOT_DIR = fs.existsSync(path.join(CANDIDATE_ROOT, "messenger_call_audio2.py"))
  ? CANDIDATE_ROOT
  : process.cwd();

const MAIN_RAW = path.join(ROOT_DIR, "call_main_raw.wav");
const BG_RAW = path.join(ROOT_DIR, "call_bg_raw.wav");
const PY_SCRIPT = path.join(ROOT_DIR, "messenger_call_audio2.py");

function safeUnlink(fp) {
  if (!fp) return;
  try {
    if (fs.existsSync(fp)) fs.unlinkSync(fp);
  } catch (_) {}
}

function parseIntStrict(str) {
  const raw = String(str ?? "").trim();
  if (!/^-?\d+$/.test(raw)) return null;
  return parseInt(raw, 10);
}

function runBin(bin, args, timeout = 120000) {
  return new Promise((resolve) => {
    execFile(
      bin,
      args,
      { cwd: ROOT_DIR, timeout, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        resolve({
          ok: !err,
          stdout: String(stdout || ""),
          stderr: String(stderr || ""),
          error: err ? err.message : ""
        });
      }
    );
  });
}

async function runPy(args, timeout = 15000) {
  if (!fs.existsSync(PY_SCRIPT)) {
    return { ok: false, error: `messenger_call_audio2.py পাওয়া যায়নি (${PY_SCRIPT})` };
  }
  const r = await runBin("python3", [PY_SCRIPT, ...args], timeout);
  const lines = r.stdout.trim().split(/\r?\n/).filter(Boolean);
  for (let i = lines.length - 1; i >= 0; i--) {
    try {
      return JSON.parse(lines[i]);
    } catch (_) {}
  }
  return {
    ok: false,
    error: (r.stderr || r.stdout || r.error || "Unknown Python error").slice(-250)
  };
}

async function downloadFromUrl(url, outBase) {
  if (!/^https?:\/\//i.test(String(url || ""))) return null;
  const yt = await runBin(
    "yt-dlp",
    [
      "--no-playlist",
      "--socket-timeout",
      "20",
      "-f",
      "bestaudio[ext=m4a]/bestaudio/best",
      "-o",
      `${outBase}.%(ext)s`,
      url
    ],
    120000
  );
  if (yt.ok) {
    const dir = path.dirname(outBase);
    const prefix = path.basename(outBase) + ".";
    const found = fs
      .readdirSync(dir)
      .find((fn) => fn.startsWith(prefix) && !fn.endsWith(".part"));
    if (found) {
      const fp = path.join(dir, found);
      if (fs.statSync(fp).size > 1000) return fp;
      safeUnlink(fp);
    }
  }
  try {
    const res = await axios.get(url, {
      responseType: "arraybuffer",
      timeout: 60000,
      maxRedirects: 5
    });
    const fp = `${outBase}.bin`;
    fs.writeFileSync(fp, Buffer.from(res.data || []));
    if (fs.existsSync(fp) && fs.statSync(fp).size > 1000) return fp;
    safeUnlink(fp);
  } catch (_) {}
  return null;
}

async function getAttachmentPath(event, tmpBase) {
  const atts = event?.messageReply?.attachments || event?.attachments || [];
  const media = atts.find((a) => {
    const t = String(a?.type || "").toLowerCase();
    const u = a?.url || a?.playable_url || a?.audio_url;
    if (!u) return false;
    if (["audio", "video", "file"].includes(t)) return true;
    return /\.(mp3|mp4|m4a|wav|ogg|opus|webm|aac|flac)(\?|$)/i.test(String(u));
  });
  if (!media) return null;
  const url = media.url || media.playable_url || media.audio_url;
  return downloadFromUrl(url, tmpBase);
}

async function toCleanWav(inputPath, outWav) {
  const res = await runBin(
    "ffmpeg",
    ["-y", "-i", inputPath, "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", outWav],
    120000
  );
  return res.ok && fs.existsSync(outWav) && fs.statSync(outWav).size > 1000;
}

function volZoneText(v) {
  if (v === 0) return "Mute";
  if (v <= 100) return "Clean";
  if (v <= 200) return "Loud Boost (Clear High)";
  return "EXTREME OVERDRIVE";
}

function formatStatus(st) {
  return (
    `Call Audio Status (ID 2 / Echo)\n` +
    `• Main: ${st.hasMain ? "Ready" : "Empty"} (${st.mainVol}% — ${volZoneText(st.mainVol)})\n` +
    `• BG: ${st.hasBg ? "Ready" : "Off"} (${st.bgVol}%)\n` +
    `• Eco: ${st.eco} (${st.eco === 1 ? "Single ID / Normal" : `${st.eco} IDs Overlap`})\n` +
    `• Playing: ${st.playing ? "YES" : "NO"}\n` +
    `• Browser: ${st.browserRunning ? "OPEN" : "CLOSED"}\n` +
    `• Engine: ${st.running ? "LIVE" : "STANDBY"}`
  );
}

function extractInvokedName(commandName, event) {
  const first = String(event?.body || "").trim().split(/\s+/)[0] || "";
  const clean = first.replace(/^[^a-zA-Z0-9]+/, "").toLowerCase();
  if (["call2-0", "vol2", "eco2", "jam2", "live2", "call2", "vcall2", "mic2"].includes(clean)) return clean;
  if (commandName) return String(commandName).toLowerCase();
  return clean || "call2";
}

async function handleSwapTrack(target, rawArg, event, reply) {
  const isBg = target === "bg";
  const dest = isBg ? BG_RAW : MAIN_RAW;
  const tmpBase = path.join(ROOT_DIR, `tmp_call_${target}_${Date.now()}`);
  const wavTmp = `${tmpBase}.wav`;
  let dl = null;

  try {
    const link = /^https?:\/\//i.test(String(rawArg || "")) ? rawArg : "";
    dl = link ? await downloadFromUrl(link, tmpBase) : await getAttachmentPath(event, tmpBase);
    if (!dl) {
      return reply(
        `❌ অডিও/ভিডিওতে রিপ্লাই দিন অথবা লিংক দিন: ${isBg ? "live2 bg <url>" : "live <url>"}`
      );
    }
    const ok = await toCleanWav(dl, wavTmp);
    if (!ok) {
      return reply("❌ ffmpeg দিয়ে অডিও কনভার্ট করা যায়নি।");
    }
    // Atomic swap: old track keeps playing cleanly until rename finishes.
    fs.renameSync(wavTmp, dest);
    const st = await runPy(["reload"], 10000);
    if (!st.ok) return reply(`❌ অডিও রিলোড এরর: ${st.error || "Unknown"}`);
    const label = isBg ? "BG অডিও" : "মেইন অডিও";
    if (st.playing) {
      return reply(
        `✅ ${label} লাইভ চেঞ্জ হয়েছে! (কলে এখনই নতুনটা বাজছে | Vol: ${st.mainVol}% | Eco: ${st.eco})`
      );
    }
    return reply(
      `✅ ${label} সেট হয়েছে! (Vol: ${st.mainVol}% | Eco: ${st.eco}) — চালু করতে: call2 play`
    );
  } finally {
    safeUnlink(dl);
    safeUnlink(wavTmp);
  }
}

module.exports = {
  config: {
    name: "call2",
    aliases: ["vcall2", "mic2", "call2-0", "vol2", "eco2", "live2", "jam2"],
    version: "2.0.0",
    author: "Siyamvirus",
    countDown: 1,
    role: 2,
    shortDescription: "Realtime call audio controller for ID 2 / Echo (vol2 0-400, eco2 1-20, live2, call2-0)",
    longDescription:
      "Zero-lag virtual mic control for Messenger Web calls with instant volume, multi-device eco, live track swap, and call2-0 hangup.",
    category: "admin",
    guide:
      "call2-0 | call2 play | call stop | call vol | vol <0-400> | eco <1-20> | live <url|reply> | live bg <url|off> | call bgvol <0-400>"
  },

  onStart: async function ({ args, message, event, api, commandName }) {
    const reply = (text) =>
      message && typeof message.reply === "function"
        ? message.reply(text)
        : api.sendMessage(text, event.threadID, event.messageID);

    const invoked = extractInvokedName(commandName, event);
    const firstArg = String(args[0] || "").toLowerCase();

    let action = "";
    let rest = [];

    if (invoked === "call2-0") {
      action = "hangup";
      rest = args;
    } else if (invoked === "vol2") {
      action = "vol";
      rest = args;
    } else if (invoked === "eco2") {
      action = "eco";
      rest = args;
    } else if (invoked === "live2") {
      action = "live";
      rest = args;
    } else if (invoked === "jam2") {
      action = "jam";
      rest = args;
    } else if (false) {
      action = "live";
      rest = args;
    } else {
      if (["0", "-0", "hangup", "leave", "exit", "off", "cut"].includes(firstArg)) {
        action = "hangup";
        rest = args.slice(1);
      } else if (["vol", "main", "mv", "volume"].includes(firstArg)) {
        action = "vol";
        rest = args.slice(1);
      } else if (["bgvol", "bv"].includes(firstArg)) {
        action = "bgvol";
        rest = args.slice(1);
      } else if (["eco", "echo"].includes(firstArg)) {
        action = "eco";
        rest = args.slice(1);
      } else if (["live", "set"].includes(firstArg)) {
        action = "live";
        rest = args.slice(1);
      } else if (firstArg === "bg") {
        action = "bg";
        rest = args.slice(1);
      } else if (["play", "join", "start"].includes(firstArg)) {
        action = "play";
      } else if (firstArg === "stop") {
        action = "stop";
      } else if (["ss", "screenshot", "shot"].includes(firstArg)) {
        action = "ss";
      } else {
        action = "status";
      }
    }

    if (action === "ss") {
      const { execFile, execSync } = require("child_process");
      const _fs = require("fs");
      const _os = require("os");
      const _path = require("path");
      const outPath = "/tmp/p4_ss.png";
      const wmPath = "/tmp/p4_ss_wm.png";
      const badgePath = "/tmp/p4_ss_live.png";

      // Auto-install bundled repo fonts on any new VPS
      try {
        const _localFonts = _path.join(_os.homedir(), ".local/share/fonts");
        const _repoFonts = _path.join(process.cwd(), "fonts");
        if (_fs.existsSync(_repoFonts)) {
          _fs.mkdirSync(_localFonts, { recursive: true });
          let _copied = false;
          for (const f of _fs.readdirSync(_repoFonts)) {
            if (!f.endsWith(".ttf")) continue;
            const _d = _path.join(_localFonts, f);
            if (!_fs.existsSync(_d)) { _fs.copyFileSync(_path.join(_repoFonts, f), _d); _copied = true; }
          }
          if (_copied) execSync("fc-cache -f " + _localFonts);
        }
      } catch (_) {}

      const formatEtime = (et) => {
        const m = String(et || "").trim().match(/^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$/);
        if (!m) return et || "unknown";
        const d = parseInt(m[1] || "0", 10);
        const h = parseInt(m[2] || "0", 10) + d * 24;
        const mn = parseInt(m[3] || "0", 10);
        const sc = parseInt(m[4] || "0", 10);
        return `${h}h ${String(mn).padStart(2, "0")}m ${String(sc).padStart(2, "0")}s`;
      };

      const detectInCall = (imgPath) => {
        try {
          // Real groupcall canvas on left side (x=10..940, y=90..590) is dark AND has a red hangup button
          const meanStr = execSync(`convert "${imgPath}" -crop 920x480+15+95 +repage -colorspace Gray -format "%[fx:mean]" info:`, { encoding: "utf8", timeout: 8000 }).trim();
          const meanVal = parseFloat(meanStr);
          const redStr = execSync(`convert "${imgPath}" -crop 920x480+15+95 +repage -fuzz 22% -fill white -opaque "rgb(234,67,53)" -fill black +opaque white -format "%[fx:mean]" info:`, { encoding: "utf8", timeout: 8000 }).trim();
          const redRatio = parseFloat(redStr);
          return (Number.isFinite(meanVal) && meanVal < 0.45 && Number.isFinite(redRatio) && redRatio > 0.001);
        } catch (_) {
          return _fs.existsSync("/tmp/call_start_p4.txt");
        }
      };

      const getUptime = (imgPath) => {
        try {
          const inCall = imgPath ? detectInCall(imgPath) : _fs.existsSync("/tmp/call_start_p4.txt");
          if (!inCall) {
            try { if (_fs.existsSync("/tmp/call_start_p4.txt")) _fs.unlinkSync("/tmp/call_start_p4.txt"); } catch (_) {}
            return null;
          }
          let t0 = 0;
          if (_fs.existsSync("/tmp/call_start_p4.txt")) {
            t0 = parseInt(_fs.readFileSync("/tmp/call_start_p4.txt", "utf8").trim(), 10);
          }
          if (!Number.isFinite(t0) || t0 <= 0) {
            t0 = Date.now();
            _fs.writeFileSync("/tmp/call_start_p4.txt", String(t0), "utf8");
          }
          const sec = Math.max(0, Math.floor((Date.now() - t0) / 1000));
          const h = Math.floor(sec / 3600);
          const mn = Math.floor((sec % 3600) / 60);
          const sc = sec % 60;
          return `${h}h ${String(mn).padStart(2, "0")}m ${String(sc).padStart(2, "0")}s`;
        } catch (_) {}
        return null;
      };

      const escXml = (t) => String(t || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

      // NEVER save/reuse previous group name — only use what user typed RIGHT NOW
      const grpName = args.slice(1).join(" ").trim();
      const cleanLine = grpName.replace(/[\u200B-\u200F\u202A-\u202E\uFE00-\uFE0F]/g, "").replace(/\s+/g, " ").trim();
      const vis = Array.from(cleanLine).filter(ch => ch.codePointAt(0) >= 0x20).join("");
      const readable = vis.normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
      const shortName = Array.from(readable).length > 55 ? Array.from(readable).slice(0, 52).join("") + "..." : readable;

      return await new Promise((resolve) => {
        execFile("import", ["-window", "root", outPath], { env: { ...process.env, DISPLAY: ":102" }, timeout: 15000 }, async (err) => {
          if (err || !_fs.existsSync(outPath)) {
            return resolve(message.reply("Screenshot nite parini: " + (err ? err.message : "file missing")));
          }
          const _up = getUptime(outPath);
          const pangoTxt = _up
            ? (shortName ? `CALL DURATION  •  ${escXml(shortName)}  •  ${_up}` : `CALL DURATION  •  ${_up}`)
            : (shortName ? `NO ACTIVE CALL  •  ${escXml(shortName)}` : `NO ACTIVE CALL`);
          const wmArgs = [
            outPath,
            "-gravity", "Center",
            "-font", "DejaVu-Sans", "-pointsize", "52",
            "-fill", "rgba(220,38,38,0.48)", "-stroke", "rgba(220,38,38,0.48)", "-strokewidth", "2",
            "-annotate", "-16x-16-160-40", "IBNA PRINCE",
            "-gravity", "East",
            "-font", "DejaVu-Sans", "-pointsize", "46",
            "-fill", "rgba(220,38,38,0.52)", "-stroke", "rgba(220,38,38,0.52)", "-strokewidth", "2",
            "-annotate", "-16x-16+55+120", "PRINCE\nVIRUS",
            "-stroke", "none",
            wmPath
          ];
          execFile("convert", wmArgs, { timeout: 15000 }, (e1) => {
            const baseImg = (!e1 && _fs.existsSync(wmPath)) ? wmPath : outPath;
            execFile("convert", [
              "(",
              "-background", "#1B8E3E", "-fill", "#FFFFFF",
              "-font", "DejaVu-Sans", "-pointsize", "18",
              "-gravity", "Center", "-size", "1240x52",
              "pango:" + pangoTxt, "-extent", "1280x52",
              ")",
              baseImg,
              "-append",
              badgePath
            ], { timeout: 15000 }, async (e2) => {
              const finalPath = (!e2 && _fs.existsSync(badgePath)) ? badgePath : baseImg;
              try {
                await message.reply({ body: _up ? (shortName ? `CALL DURATION — ${shortName}\nTime: ${_up}` : `CALL DURATION\nTime: ${_up}`) : `NO ACTIVE CALL`, attachment: _fs.createReadStream(finalPath) });
              } catch (e) {
                await message.reply("SS pathate parini: " + e.message);
              }
              resolve();
            });
          });
        });
      });
    }

    if (action === "hangup") {
      try { require("fs").unlinkSync("/tmp/call_start_p4.txt"); } catch (_) {}
      const force = String(rest[0] || "").toLowerCase() === "force";
      const res = await runPy(force ? ["hangup", "force"] : ["hangup"], 35000);
      if (res.hung_up) {
        return reply(`📴 [ID 2] কল কেটে নেমে গেছি! (${res.method})`);
      }
      return reply(
        `🛑 অডিও বন্ধ করা হয়েছে, তবে কল বাটন অটো-ক্লিক হয়নি।\nকারণ: ${res.error || res.detail || "Leave/End button পাওয়া যায়নি"} (দরকার হলে call2-0 force দিন)`
      );
    }

    if (action === "vol") {
      const num = parseIntStrict(rest[0]);
      if (num === null) {
        const st = await runPy(["status"], 5000);
        if (!st.ok) return reply(`❌ Status এরর: ${st.error}`);
        return reply(
          `🔊 বর্তমান Main Volume: ${st.mainVol}% (${volZoneText(st.mainVol)})\n` +
            `• BG Volume: ${st.bgVol}% | Eco: ${st.eco} | Jam: ${st.jam ?? 1}\n` +
            `• পরিষ্কার সর্বোচ্চ: 100%–200% | এক্সট্রিম ওভারড্রাইভ: 201%–400%\n` +
            `বদলাতে: vol2 200 বা vol2 400`
        );
      }
      const vol = Math.max(0, Math.min(400, num));
      const st = await runPy(["vol", String(vol)], 5000);
      if (!st.ok) return reply(`❌ Volume এরর: ${st.error}`);
      return reply(`🔊 [ID 2] Live Volume: ${st.mainVol}% (${volZoneText(st.mainVol)})`);
    }

    if (action === "bgvol") {
      const num = parseIntStrict(rest[0]);
      if (num === null) {
        const st = await runPy(["status"], 5000);
        if (!st.ok) return reply(`❌ Status এরর: ${st.error}`);
        return reply(`🎵 বর্তমান BG Volume: ${st.bgVol}% (বদলাতে: call2 bgvol 0–400)`);
      }
      const vol = Math.max(0, Math.min(400, num));
      const st = await runPy(["bgvol", String(vol)], 5000);
      if (!st.ok) return reply(`❌ BG Volume এরর: ${st.error}`);
      return reply(`🎵 Live BG Volume: ${st.bgVol}%`);
    }

    if (action === "eco") {
      const num = parseIntStrict(rest[0]);
      if (num === null) {
        const st = await runPy(["status"], 5000);
        if (!st.ok) return reply(`❌ Status এরর: ${st.error}`);
        return reply(
          `👥 বর্তমান Eco: ${st.eco} (${st.eco === 1 ? "স্বাভাবিক ১ আইডি" : `${st.eco}টা আইডির পরিষ্কার ডাবল ভয়েস`})\nবদলাতে: eco2 1 থেকে eco2 20`
        );
      }
      const eco = Math.max(1, Math.min(20, num));
      const st = await runPy(["eco", String(eco)], 5000);
      if (!st.ok) return reply(`❌ Eco এরর: ${st.error}`);
      return reply(
        `👥 [ID 2] Live Eco: ${st.eco} (${st.eco === 1 ? "স্বাভাবিক ১ আইডি" : `${st.eco}টা আইডির পরিষ্কার ডাবল ভয়েস (কম ঘের)`})`
      );
    }

    if (action === "jam") {
    const num = parseIntStrict(rest[0]);
    if (num === null) {
      const st = await runPy(["status"], 5000);
      if (!st.ok) return reply(`❌ Status এরর: ${st.error}`);
      const jv = st.jam ?? 1;
      return reply(`🔥 বর্তমান Jam: ${jv} (${jv === 1 ? "বন্ধ" : jv + "টা আইডির ঘন/জাম ইফেক্ট"})\nবদলাতে: jam2 1 থেকে jam2 20`);
    }
    const jam = Math.max(1, Math.min(20, num));
    const st = await runPy(["jam", String(jam)], 5000);
    if (!st.ok) return reply(`❌ Jam এরর: ${st.error}`);
    const jv = st.jam ?? jam;
    return reply(`🔥 [ID 2] Live Jam: ${jv} (${jv === 1 ? "বন্ধ (স্বাভাবিক ১ আইডি)" : jv + "টা আইডির আগের জাম/ঘের ইফেক্ট"})`);
  }

  if (action === "bg" || (action === "live" && String(rest[0] || "").toLowerCase() === "bg")) {
      const bgArg = action === "bg" ? rest[0] : rest[1];
      if (["off", "stop", "clear"].includes(String(bgArg || "").toLowerCase())) {
        safeUnlink(BG_RAW);
        const st = await runPy(["reload"], 10000);
        return reply(
          `🔇 ব্যাকগ্রাউন্ড লেয়ার বন্ধ করা হয়েছে। (Main Playing: ${st.playing ? "YES" : "NO"})`
        );
      }
      return handleSwapTrack("bg", bgArg, event, reply);
    }

    if (action === "live") {
      return handleSwapTrack("main", rest[0], event, reply);
    }

    if (action === "play") {
      try { if (!require("fs").existsSync("/tmp/call_start_p4.txt")) require("fs").writeFileSync("/tmp/call_start_p4.txt", String(Date.now()), "utf8"); } catch (_) {}
      if (!fs.existsSync(MAIN_RAW)) {
        return reply(
          "❌ আগে অডিও সেট করুন: অডিও/ভিডিওতে রিপ্লাই দিয়ে `live2` অথবা `live2 <url>` লিখুন।"
        );
      }
      const st = await runPy(["play"], 10000);
      if (!st.ok) return reply(`❌ চালু করা যায়নি: ${st.error}`);
      return reply(
        `▶️ [ID 2] Audio ON! (Vol: ${st.mainVol}% | Eco: ${st.eco} | Jam: ${st.jam ?? 1} | BG: ${st.hasBg ? st.bgVol + "%" : "Off"})`
      );
    }

    if (action === "stop") {
      const st = await runPy(["stop"], 5000);
      if (!st.ok) return reply(`❌ বন্ধ করতে সমস্যা: ${st.error}`);
      return reply("⏹️ Audio STOP (কল চলতেই থাকবে; নামতে হলে call2-0 দিন)");
    }

    const st = await runPy(["status"], 5000);
    if (!st.ok) return reply(`❌ Status এরর: ${st.error}`);
    return reply(formatStatus(st));
  }
};
