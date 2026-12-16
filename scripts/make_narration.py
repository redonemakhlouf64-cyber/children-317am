"""Generate English dialogue/narration for all eight episodes with edge-tts.

Each line is spoken by its cast voice, pitch-shifted for character, trimmed,
and time-fitted into its authored slot (speed up only as much as needed).
The script also derives a 30 fps mouth-amplitude envelope per line, which the
character rig reads for lip sync.

Outputs
-------
narration/lines/epNN_lNN.mp3/.wav/.json   per-line speech + metadata
narration/epNN_narration.wav              mono 48 kHz 60.000 s timeline
narration/lipsync.json                    per-line envelopes for shots.py
narration/manifest.json                   durations, fitted rates, levels

Usage
-----
python scripts/make_narration.py [--episodes 1,2] [--offline] [--force]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

SR = 48000
NARR = config.ROOT / "narration"
LINES = NARR / "lines"
FPS = config.FPS


# ---------------------------------------------------------------------------
def ffprobe_duration(path: Path) -> float:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=nw=1:nk=1", str(path)])
    return float(out.decode().strip())


def to_wav(src: Path, dst: Path):
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(src),
                           "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le",
                           str(dst)])


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def write_wav(path: Path, mono: np.ndarray):
    pcm = (np.clip(mono, -1, 1) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def trim(a: np.ndarray, thr=0.012, pad=0.03) -> np.ndarray:
    blk = int(0.01 * SR)
    n = len(a) // blk
    if n == 0:
        return a
    blocks = np.sqrt(np.mean(a[:n * blk].reshape(n, blk) ** 2, axis=1))
    act = np.where(blocks > thr)[0]
    if len(act) == 0:
        return a
    s = max(0, int(act[0] * blk - pad * SR))
    e = min(len(a), int((act[-1] + 1) * blk + pad * SR))
    return a[s:e]


async def synth(text, voice, rate, pitch, out: Path, tries=6):
    import edge_tts
    last = None
    for attempt in range(tries):
        try:
            kw = {"voice": voice}
            if rate:
                kw["rate"] = rate
            if pitch:
                kw["pitch"] = pitch
            await edge_tts.Communicate(text, **kw).save(str(out))
            if out.exists() and out.stat().st_size > 1200:
                return
            last = RuntimeError("empty mp3")
        except Exception as e:
            last = e
            await asyncio.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"edge-tts failed for {text!r}: {last}")


def time_stretch(a: np.ndarray, ratio: float) -> np.ndarray:
    """Cheap WSOLA-lite: resample then preserve pitch by granular overlap."""
    if abs(ratio - 1.0) < 0.015:
        return a
    # produce ratio*target length by granular overlap-add at original pitch
    target_len = int(len(a) / ratio)
    win = 2048
    hop_out = 512
    n = target_len
    out = np.zeros(n + win, dtype=np.float32)
    norm = np.zeros(n + win, dtype=np.float32)
    w = np.hanning(win).astype(np.float32)
    pos = 0
    rng = np.random.default_rng(3)
    while pos < n:
        src = int(pos * ratio)
        src = max(0, min(len(a) - win - 1, src))
        seg = a[src:src + win] * w
        out[pos:pos + win] += seg
        norm[pos:pos + win] += w
        pos += hop_out
        if src >= len(a) - win - 1:
            break
    out = out[:n] / np.maximum(norm[:n], 1e-3)
    return out.astype(np.float32)


def envelope(a: np.ndarray, start_s: float, end_s: float):
    """30 fps RMS mouth amplitudes for [start_s, end_s] of the episode."""
    n = int(round((end_s - start_s) * FPS))
    if n <= 0:
        return []
    vals = []
    for i in range(n):
        s = int((i / FPS) * SR)
        e = int(((i + 1) / FPS) * SR)
        seg = a[s:e]
        if len(seg) == 0:
            vals.append(0.0)
            continue
        vals.append(float(np.sqrt(np.mean(seg ** 2))))
    v = np.array(vals, dtype=np.float32)
    if v.max() > 1e-5:
        v = v / v.max()
    # noise gate + gentle curve; keeps mouth closed between words
    v = np.clip((v - 0.06) / 0.94, 0, 1) ** 0.85
    # 2-frame smoothing so visemes do not strobe
    if len(v) > 2:
        v = np.convolve(v, np.ones(3) / 3, mode="same")
    return [round(float(x), 4) for x in v]


def make_line(ep: int, line: dict, idx: int, offline=False, force=False):
    v = config.VOICES[line["speaker"]]
    lip_id = f"ep{ep:02d}_l{idx + 1:02d}"
    mp3 = LINES / f"{lip_id}.mp3"
    wav = LINES / f"{lip_id}.wav"
    meta_path = LINES / f"{lip_id}.json"
    slot = line["abs_end"] - line["abs_start"]
    target = max(0.4, slot - 0.10)

    meta = None
    if meta_path.exists() and not force:
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            meta = None
    need_meta = (meta is None or meta.get("text") != line["text"] or
                 meta.get("voice") != v["voice"] or
                 abs(meta.get("slot", 0) - slot) > 1e-4)
    if not offline and (need_meta or force):
        rate_pct = 0
        for attempt in range(5):
            rate = f"{rate_pct:+d}%"
            asyncio.run(synth(line["text"], v["voice"], rate, v["pitch"], mp3))
            to_wav(mp3, wav)
            a = trim(read_wav(wav))
            dur = len(a) / SR
            if dur <= target:
                break
            need = dur / target
            rate_pct = min(60, int(round((need - 1.0) * 100)) + rate_pct + 2)
        write_wav(wav, a)
        dur = len(a) / SR
        env = envelope(a, 0, dur)
        meta = {"episode": ep, "index": idx, "speaker": line["speaker"],
                "text": line["text"], "voice": v["voice"],
                "pitch": v["pitch"], "rate": f"{rate_pct:+d}%",
                "dur": round(dur, 4), "slot": round(slot, 4),
                "start": round(line["abs_start"], 4),
                "end": round(line["abs_end"], 4),
                "env": env, "fps": FPS}
        meta_path.write_text(json.dumps(meta))
        print(f"[narr] {lip_id} {line['speaker']:8s} {dur:5.2f}s / {slot:4.2f}s "
              f"rate={rate_pct:+d}%  {line['text'][:44]!r}", flush=True)
    else:
        if not mp3.exists():
            raise SystemExit(f"[narr] offline but missing {mp3.name}; run online first")
        if need_meta or not wav.exists():
            to_wav(mp3, wav)
            a = trim(read_wav(wav))
            write_wav(wav, a)
            dur = len(a) / SR
            meta = {"episode": ep, "index": idx, "speaker": line["speaker"],
                    "text": line["text"], "voice": v["voice"],
                    "pitch": v["pitch"], "rate": "+0%",
                    "dur": round(dur, 4), "slot": round(slot, 4),
                    "start": round(line["abs_start"], 4),
                    "end": round(line["abs_end"], 4),
                    "env": envelope(a, 0, dur), "fps": FPS}
            meta_path.write_text(json.dumps(meta))
        print(f"[narr] {lip_id} cached {meta['dur']:.2f}s", flush=True)
    return meta


def build_episode(ep: int, offline=False, force=False, only=None):
    lines = []
    seen = {}
    for line in config.lines_for(ep):
        seen[line["text"]] = seen.get(line["text"], -1) + 1
        lines.append(line)
    metas = []
    for i, line in enumerate(lines):
        if only and (i + 1) not in only:
            continue
        metas.append(make_line(ep, line, i, offline=offline, force=force))
    # build timeline from all metas (including cached ones)
    all_meta = []
    for i in range(len(lines)):
        p = LINES / f"ep{ep:02d}_l{i + 1:02d}.json"
        all_meta.append(json.loads(p.read_text()))
    total = int(config.EPISODE_SECONDS * SR)
    track = np.zeros(total, dtype=np.float32)
    lip_lines = []
    for m in all_meta:
        if not m:
            continue
        a = read_wav(LINES / f"ep{ep:02d}_l{m['index'] + 1:02d}.wav")
        start = int(round(m["start"] * SR))
        # keep the actor inside the authored slot: compress if needed
        avail = int(round((m["end"] - m["start"]) * SR))
        if len(a) > avail:
            a = time_stretch(a, len(a) / avail)
        n = min(len(a), total - start)
        # small equal-power-ish fade to avoid clicks
        fade = int(0.008 * SR)
        if n > 2 * fade:
            a[:fade] *= np.linspace(0, 1, fade, dtype=np.float32)
            a[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
        track[start:start + n] += a[:n]
        env = envelope(a[:n], 0, n / SR)
        lip_lines.append({"speaker": m["speaker"], "start": m["start"],
                          "end": round(m["start"] + n / SR, 4),
                          "env": env, "fps": FPS,
                          "text": m["text"]})
    peak = float(np.max(np.abs(track))) or 1.0
    track = track / peak * 0.86
    write_wav(NARR / f"ep{ep:02d}_narration.wav", track)
    return all_meta, lip_lines, float(np.sqrt(np.mean(track ** 2)))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episodes", default="all")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", default=None, help="1-based line numbers")
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episodes == "all" else [
        int(x) for x in args.episodes.split(",") if x.strip()]
    only = {int(x) for x in args.only.split(",")} if args.only else None
    NARR.mkdir(parents=True, exist_ok=True)
    LINES.mkdir(parents=True, exist_ok=True)
    lipsync = {"fps": FPS, "episodes": {}}
    manifest = {"episodes": {}}
    for ep in eps:
        metas, lip, rms = build_episode(ep, args.offline, args.force, only)
        lipsync["episodes"][str(ep)] = lip
        manifest["episodes"][str(ep)] = {
            "lines": len(metas), "rms": round(rms, 4),
            "duration_s": config.EPISODE_SECONDS,
            "voices": sorted({m["speaker"] for m in metas}),
        }
        print(f"[narr] episode {ep}: {len(metas)} lines, rms={rms:.4f}", flush=True)
    # merge with previous runs so single-episode repairs never drop the others
    for name, fresh in (("lipsync.json", lipsync), ("manifest.json", manifest)):
        path = NARR / name
        if path.exists():
            try:
                old = json.loads(path.read_text())
                old.setdefault("episodes", {}).update(fresh["episodes"])
                fresh = old
            except Exception:
                pass
        config.save_json(path, fresh)
    print(f"[narr] wrote {NARR / 'lipsync.json'}", flush=True)


if __name__ == "__main__":
    main()
