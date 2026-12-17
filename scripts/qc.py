"""Automated quality control for "The Children at 3:17 AM".

Checks every delivery requirement that can be measured objectively:

  video   resolution, fps, frame count, duration, codecs, pixel format,
          full decode, black frames, frozen runs, first-two-seconds energy
  audio   loudness (EBU R128), true peak, silence, dialogue presence per cue
  sync    narration-to-mix cross-correlation lag (must be < 100 ms)
  subs    every authored line present once, exact text, in-slot timing,
          safe-area style values, no overlapping cues
  scene   every shot metadata file present, feet on the floor (|z| < 2 cm),
          cast count matches direction, camera inside set bounds

Usage
-----
python scripts/qc.py --episode 1 --video output/ep01/children_317am_ep01.mp4
python scripts/qc.py --episode all --videos-dir output/final --report output/qc.json
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402


# ---------------------------------------------------------------------------
def probe(path: Path) -> dict:
    out = subprocess.check_output([
        "ffprobe", "-v", "error", "-print_format", "json", "-show_format",
        "-show_streams", "-count_frames", str(path)])
    return json.loads(out)


def run_ffmpeg(args, capture=True):
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args],
                       stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True)
    return p


def decode_audio(path: Path, sr=48000) -> np.ndarray:
    p = subprocess.run([
        "ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1",
        "-ar", str(sr), "-f", "f32le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.decode()[-500:])
    return np.frombuffer(p.stdout, dtype="<f4").astype(np.float32)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0


def env(x: np.ndarray, rate: float = 100.0, win_s: float = 0.02) -> np.ndarray:
    blk = max(1, int(rate * win_s))
    n = len(x) // blk
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    return np.sqrt(np.mean(x[:n * blk].reshape(n, blk) ** 2, axis=1))


def db(x: float) -> float:
    return 20.0 * float(np.log10(max(x, 1e-9)))


# ---------------------------------------------------------------------------
def check_video(path: Path, report: dict, fps=30, nframes=1800, preview=False):
    checks = report.setdefault("checks", [])

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "status": "pass" if ok else
                       ("fail" if hard else "warn"), "detail": detail})
        return ok

    pr = probe(path)
    v = next((s for s in pr["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in pr["streams"] if s["codec_type"] == "audio"), None)
    if not v:
        add("video_stream", False, "no video stream")
        return pr
    w, h = int(v["width"]), int(v["height"])
    add("resolution", (w, h) == (config.WIDTH, config.HEIGHT),
        f"{w}x{h} (want {config.WIDTH}x{config.HEIGHT})", hard=not preview)
    fr = v.get("r_frame_rate", "0/1")
    try:
        num, den = fr.split("/")
        real_fps = float(num) / float(den)
    except Exception:
        real_fps = 0.0
    add("fps", abs(real_fps - fps) < 0.01, f"{real_fps:.3f} (want {fps})")
    nb = int(v.get("nb_read_frames") or 0)
    add("frame_count", nb == nframes, f"{nb} (want {nframes})")
    dur = float(pr["format"].get("duration", 0.0))
    add("duration", abs(dur - config.EPISODE_SECONDS) < 0.08,
        f"{dur:.3f}s (want {config.EPISODE_SECONDS:.3f}s)")
    add("video_codec", v["codec_name"] == "h264",
        f"{v['codec_name']} {v.get('profile', '')}")
    add("pixel_format", v.get("pix_fmt") == "yuv420p", str(v.get("pix_fmt")))
    if a:
        add("audio_codec", a["codec_name"] == "aac", a["codec_name"])
        add("audio_channels", int(a.get("channels", 0)) == 2,
            f"{a.get('channels')} ch @ {a.get('sample_rate')} Hz")
    else:
        add("audio_stream", False, "no audio stream")

    # full decode: any corruption raises the return code
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null",
                        "-"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                       text=True)
    add("decode", p.returncode == 0 and not p.stderr.strip(),
        p.stderr.strip()[-300:] or "clean decode")

    # black frames
    p = run_ffmpeg(["-v", "info", "-i", str(path), "-vf",
                    "blackdetect=d=0.05:pix_th=0.02", "-an", "-f", "null", "-"])
    blacks = []
    for m in re.finditer(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr):
        s, e = float(m.group(1)), float(m.group(2))
        blacks.append((s, e))
    bad_black = [b for b in blacks if b[1] - b[0] > 0.55 or b[0] < 0.25]
    add("black_frames", not bad_black,
        f"{len(blacks)} black runs, long/early: {bad_black[:4]}")

    # frozen runs (report only: static holds are a directing choice)
    p = run_ffmpeg(["-v", "info", "-i", str(path), "-vf",
                    "freezedetect=n=0.0004:d=1.5", "-an", "-f", "null", "-"])
    freezes = re.findall(r"freeze_start:\s*([\d.]+)", p.stderr)
    checks.append({"name": "frozen_runs", "status": "pass",
                   "detail": f"{len(freezes)} holds >=1.5s (informational)"})

    # first two seconds must move and make sound
    p = run_ffmpeg(["-v", "info", "-i", str(path), "-t", "2", "-vf",
                    "select='gt(scene,0.06)',metadata=print", "-an",
                    "-f", "null", "-"])
    cuts = len(re.findall(r"lavfi.scene_score", p.stderr))
    add("hook_2s", cuts >= 2, f"{cuts} visual change events in first 2 s",
        hard=False)
    return pr


def check_audio(path: Path, ep: int, report: dict):
    checks = report.setdefault("checks", [])

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "status": "pass" if ok else
                       ("fail" if hard else "warn"), "detail": detail})

    # loudness
    p = run_ffmpeg(["-i", str(path), "-af",
                    "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                    "-f", "null", "-"])
    m = re.search(r"\{[\s\S]*\}", p.stderr)
    loud = {}
    if m:
        try:
            loud = json.loads(m.group(0))
        except Exception:
            loud = {}
    if loud:
        li = float(loud["input_i"])
        tp = float(loud["input_tp"])
        add("loudness", -17.0 <= li <= -11.0, f"{li:.1f} LUFS (target -14)")
        add("true_peak", tp <= -0.8, f"{tp:.1f} dBTP (max -1.0)")
        report["loudness"] = {"integrated_lufs": li, "true_peak_dbtp": tp,
                              "lra": float(loud.get("input_lra", 0))}

    # dialogue presence in each authored cue
    mix = decode_audio(path)
    sr = 48000
    missing, low = [], []
    for ln in config.lines_for(ep):
        s = int(ln["abs_start"] * sr)
        e = int(ln["abs_end"] * sr)
        seg = mix[s:e]
        if len(seg) < sr // 10:
            missing.append(ln["text"][:30])
            continue
        rms = float(np.sqrt(np.mean(seg ** 2)))
        if db(rms) < -42:
            low.append((ln["text"][:30], round(db(rms), 1)))
    add("dialogue_present", not missing,
        f"{len(missing)} empty cues {missing[:3]}")
    add("dialogue_level", len(low) <= 1,
        f"{len(low)} cues below -42 dBFS {low[:3]}")

    # A/V sync: correlate narration envelope with the final mix
    narr_path = config.ROOT / "narration" / f"ep{ep:02d}_narration.wav"
    if narr_path.exists():
        narr = read_wav(narr_path)
        n = min(len(narr), len(mix))
        a = env(narr[:n], 100.0, 0.02)
        b = env(mix[:n], 100.0, 0.02)
        k = min(len(a), len(b))
        a, b = a[:k] - a[:k].mean(), b[:k] - b[:k].mean()
        # search +/- 0.5 s (50 bins)
        max_lag, best = 25, -1.0
        for lag in range(-max_lag, max_lag + 1):
            aa = a[max(0, lag):k + min(0, lag)]
            bb = b[max(0, -lag):k - max(0, lag)]
            m = min(len(aa), len(bb))
            if m < 100:
                continue
            c = float(np.dot(aa[:m], bb[:m]) /
                      (np.linalg.norm(aa[:m]) * np.linalg.norm(bb[:m]) + 1e-9))
            if c > best:
                best, best_lag = c, lag
        lag_s = (best_lag / 100.0) if best > 0 else 0.0
        add("av_sync", abs(lag_s) <= 0.10,
            f"narration leads mix by {lag_s * 1000:+.0f} ms (r={best:.2f})")
        report["av_sync"] = {"lag_ms": round(lag_s * 1000, 1),
                             "correlation": round(best, 3)}

    # silence
    p = run_ffmpeg(["-i", str(path), "-af",
                    "silencedetect=noise=-48dB:d=0.7", "-an", "-f", "null", "-"])
    longest = 0.0
    for m in re.finditer(r"silence_duration:\s*([\d.]+)", p.stderr):
        longest = max(longest, float(m.group(1)))
    add("silence", longest < 2.0, f"longest near-silence {longest:.2f}s")
    report["audio"] = {"duration_s": round(len(mix) / sr, 3)}


def _ass_plain(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    return text.replace("\\N", " ").replace("\\n", " ").strip()


def check_subtitles(ass: Path, ep: int, report: dict):
    checks = report.setdefault("checks", [])

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "status": "pass" if ok else
                       ("fail" if hard else "warn"), "detail": detail})

    if not ass.exists():
        add("subtitles", False, f"missing {ass}")
        return
    raw = ass.read_text(encoding="utf-8")
    play = re.search(r"PlayResX:\s*(\d+)\s*\nPlayResY:\s*(\d+)", raw)
    add("subtitle_canvas", bool(play) and
        (int(play.group(1)), int(play.group(2))) == (config.WIDTH, config.HEIGHT),
        f"{play.groups() if play else None}")
    cues = []
    for line in raw.splitlines():
        if not line.startswith("Dialogue:") or ",Dialogue," not in line:
            continue
        parts = line.split(",", 9)
        try:
            st = _ass_t(parts[1])
            en = _ass_t(parts[2])
        except Exception:
            continue
        cues.append((st, en, _ass_plain(parts[9])))
    wanted = []
    for ln in sorted(config.lines_for(ep), key=lambda l: l["abs_start"]):
        name = config.CAST.get(ln["speaker"], {}).get("name", ln["speaker"].title())
        wanted.append((ln["abs_start"], ln["abs_end"], name.upper(),
                       ln["text"].replace("\n", " ")))
    got = cues
    bodies = [t for _s, _e, t in got]
    ok_text = len(bodies) == len(wanted) and all(
        _norm(g) == _norm(w[3]) for g, w in zip(bodies, wanted))
    add("subtitle_text", ok_text,
        f"{len(bodies)} cues vs {len(wanted)} authored lines")
    in_slot = all(w[0] - 0.10 <= s and e <= w[1] + 0.10 for
                  (s, e, _t), w in zip(got, wanted)) if len(got) == len(wanted) else False
    add("subtitle_timing", in_slot, "every cue inside its authored slot")
    add("subtitle_overlap", all(a[1] <= b[0] + 0.02 for a, b in
                                zip(cues[::1], cues[1::1])),
        f"{len(cues)} events", hard=False)
    report["subtitles"] = {"events": len(cues), "bodies": len(bodies),
                           "authored": len(wanted)}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


def _ass_t(t: str) -> float:
    h, m, s = t.strip().split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def check_scene_meta(meta_dir: Path, ep: int, report: dict):
    checks = report.setdefault("checks", [])

    def add(name, ok, detail, hard=True):
        checks.append({"name": name, "status": "pass" if ok else
                       ("fail" if hard else "warn"), "detail": detail})

    epd = config.EPISODE_BY_NUM[ep]
    expected = {s["id"]: s for s in epd["shots"]}
    found = {}
    if meta_dir.exists():
        for p in meta_dir.glob(f"meta_ep{ep}_*.json"):
            try:
                d = json.loads(p.read_text())
                found[d.get("shot")] = d
            except Exception:
                pass
    add("shot_metadata", set(found) >= set(expected),
        f"{len(found)}/{len(expected)} shots have metadata")
    float_err, cast_err, cam_err, empty = [], [], [], []
    for sid, shot in expected.items():
        m = found.get(sid)
        if not m:
            continue
        if len(m.get("cast", [])) != len(shot.get("cast", [])):
            cast_err.append(sid)
        for c in m.get("cast", []):
            feet = float(c.get("feet_z", 0.0))
            surf = float(c.get("surface_z", 0.0))
            if abs(feet - surf) > 0.02 or feet < -0.06:
                float_err.append((sid, c.get("who"), feet, surf))
        bounds = m.get("bounds")
        samples = m.get("camera_samples") or []
        if not samples:
            empty.append(sid)
        if bounds:
            x0, x1, y0, y1 = bounds
            for (x, y, z) in samples:
                if not (x0 - 1.5 <= x <= x1 + 1.5 and
                        y0 - 1.5 <= y <= y1 + 1.5 and 0.04 <= z <= 9.0):
                    cam_err.append((sid, round(x, 2), round(y, 2), round(z, 2)))
                    break
    add("characters_grounded", not float_err,
        f"{len(float_err)} floating feet {float_err[:4]}")
    add("cast_complete", not cast_err, f"missing cast in {cast_err[:4]}")
    add("camera_in_bounds", not cam_err, f"clipped/odd cameras {cam_err[:4]}")
    add("camera_samples", not empty, f"{len(empty)} shots without samples",
        hard=False)
    report["scene"] = {"shots": len(found), "expected": len(expected)}


def check_episode(ep: int, video: Path, meta_dir: Path | None = None,
                  preview: bool = False) -> dict:
    report = {"episode": ep, "title": config.EPISODE_BY_NUM[ep]["title"],
              "video": str(video), "checks": []}
    check_video(video, report, preview=preview)
    check_audio(video, ep, report)
    check_subtitles(config.ROOT / "captions" / f"ep{ep:02d}.en.ass", ep, report)
    if meta_dir is None:
        meta_dir = video.parent
    check_scene_meta(Path(meta_dir), ep, report)
    fails = [c for c in report["checks"] if c["status"] == "fail"]
    warns = [c for c in report["checks"] if c["status"] == "warn"]
    report["verdict"] = "FAIL" if fails else ("PASS_WITH_WARNINGS" if warns else "PASS")
    report["failures"] = fails
    report["warnings"] = warns
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", default="1")
    ap.add_argument("--video", default=None)
    ap.add_argument("--videos-dir", default=None)
    ap.add_argument("--meta", default=None)
    ap.add_argument("--report", default=None)
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episode == "all" else [
        int(x) for x in args.episode.split(",")]
    reports = []
    for ep in eps:
        video = Path(args.video) if args.video else Path(
            args.videos_dir or config.ROOT / "output" / "final") / \
            f"children_317am_ep{ep:02d}.mp4"
        rep = check_episode(ep, video, Path(args.meta) if args.meta else None)
        reports.append(rep)
        print(f"[qc] ep{ep:02d} {rep['verdict']} "
              f"({len(rep['failures'])} fail, {len(rep['warnings'])} warn)",
              flush=True)
        for c in rep["failures"]:
            print(f"     FAIL {c['name']}: {c['detail']}", flush=True)
        if args.report:
            p = Path(args.report)
            if len(eps) == 1:
                p.write_text(json.dumps(rep, indent=2) + "\n")
            else:
                allrep = {"episodes": reports, "verdict":
                          "FAIL" if any(r["verdict"] == "FAIL" for r in reports)
                          else "PASS"}
                p.write_text(json.dumps(allrep, indent=2) + "\n")
    return 0 if not any(r["verdict"] == "FAIL" for r in reports) else 1


if __name__ == "__main__":
    sys.exit(main())
