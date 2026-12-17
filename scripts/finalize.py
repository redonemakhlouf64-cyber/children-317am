"""Assemble each episode into the final vertical MP4 and run QC.

Inputs are either the CI-friendly H.264 segments written by render.py shards
(``seg_00000-00150.mp4`` ...) or a directory of PNG frames for local bakes.
The audio mix comes from make_audio.py, captions from make_captions.py.

Pipeline
--------
1. Verify all 1800 frames / full segment coverage.
2. Two-pass EBU R128 loudness normalisation (-14 LUFS, -1.5 dBTP).
3. Concat, burn ASS captions, H.264 High yuv420p CRF 17, AAC 192k, +faststart.
4. Probe + automated QC (qc.py), SHA-256, contact sheet, JSON report.

Usage
-----
python scripts/finalize.py --episode 1 --segments output/ep01/segments \
    --out output/final/children_317am_ep01.mp4
python scripts/finalize.py --episode all --segments-root output \
    --out-dir output/final
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402
import qc  # noqa: E402


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        print(p.stdout[-3000:] if p.stdout else "")
        print(p.stderr[-3000:] if p.stderr else "", file=sys.stderr)
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}")
    return p


def escape_filter_path(p: str) -> str:
    return p.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def measure_loudnorm(audio: Path):
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(audio),
           "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
           "-f", "null", "-"]
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       text=True)
    txt = p.stderr
    i, j = txt.rfind("{"), txt.rfind("}")
    if p.returncode != 0 or i < 0 or j < 0:
        print("[finalize] loudnorm measure unavailable, single pass")
        return None
    try:
        d = json.loads(txt[i:j + 1])
        for k in ("input_i", "input_tp", "input_lra", "input_thresh",
                  "target_offset"):
            float(d[k])
        return d
    except Exception:
        return None


def loudnorm_filter(meas):
    if not meas:
        return "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000"
    return ("loudnorm=I=-14:TP=-1.5:LRA=11:"
            f"measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:"
            f"measured_LRA={meas['input_lra']}:"
            f"measured_thresh={meas['input_thresh']}:"
            f"offset={meas['target_offset']}:linear=true:print_format=summary,"
            "aresample=48000")


def collect_segments(seg_dir: Path, total: int) -> list[Path]:
    segs = []
    for p in seg_dir.glob("seg_*.mp4"):
        m = re.match(r"seg_(\d{5})-(\d{5})\.mp4$", p.name)
        if m:
            segs.append((int(m.group(1)), int(m.group(2)), p))
    segs.sort()
    covered = 0
    for a, b, _p in segs:
        if a != covered:
            raise SystemExit(f"[finalize] segment gap: expected {covered}, got {a}")
        covered = b
    if covered != total:
        raise SystemExit(f"[finalize] segments cover {covered} of {total} frames")
    return [p for _a, _b, p in segs]


def build_video_input(ap, ep, total, work: Path):
    """Return ffmpeg input args for either segments or PNG frames."""
    seg_dir = Path(ap.segments) if ap.segments else None
    frames_dir = Path(ap.frames) if ap.frames else None
    if seg_dir and seg_dir.exists():
        segs = collect_segments(seg_dir, total)
        lst = work / "segments.txt"
        lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in segs))
        print(f"[finalize] ep{ep:02d}: {len(segs)} segments ({total} frames)")
        return ["-f", "concat", "-safe", "0", "-i", str(lst)], "segments"
    if frames_dir and frames_dir.exists():
        missing = [i for i in range(total)
                   if not (frames_dir / f"f_{i:05d}.png").exists()]
        if missing:
            raise SystemExit(f"[finalize] missing {len(missing)} frames, "
                             f"first {missing[:5]}")
        print(f"[finalize] ep{ep:02d}: {total} PNG frames")
        return (["-framerate", str(config.FPS), "-start_number", "0",
                 "-i", str(frames_dir / "f_%05d.png")], "frames")
    raise SystemExit("[finalize] need --segments or --frames")


def make_contact_sheet(video: Path, out: Path, ep: int):
    ff = ("fps=1/3,scale=216:384:force_original_aspect_ratio=decrease,"
          "pad=216:384:(ow-iw)/2:(oh-ih)/2:color=black,"
          "drawtext=text='EP %d':x=8:y=8:fontsize=18:fontcolor=white:"
          "box=1:boxcolor=black@0.55,tile=5x4" % ep)
    p = subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf", ff,
        "-frames:v", "1", str(out)], stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        # fontconfig free fallback
        p = subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(video), "-vf",
            "fps=1/3,scale=216:384,tile=5x4", "-frames:v", "1", str(out)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    return p.returncode == 0


def finalize_episode(ep: int, ap) -> dict:
    epd = config.EPISODE_BY_NUM[ep]
    total = epd["frame_count"]
    out = (Path(ap.out) if ap.out and ap.episode != "all" else
           Path(ap.out_dir) / f"children_317am_ep{ep:02d}.mp4").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / f".work_ep{ep:02d}"
    work.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    video_in, kind = build_video_input(ap, ep, total, work)
    audio = Path(ap.audio) if ap.audio and ap.episode != "all" else \
        config.ROOT / "audio" / f"ep{ep:02d}_mix.wav"
    ass = Path(ap.ass) if ap.ass and ap.episode != "all" else \
        config.ROOT / "captions" / f"ep{ep:02d}.en.ass"
    for p in (audio, ass):
        if not p.exists():
            raise SystemExit(f"[finalize] missing {p}")

    meas = measure_loudnorm(audio)
    if meas:
        print(f"[finalize] loudness {meas['input_i']} LUFS, "
              f"TP {meas['input_tp']} dBTP, LRA {meas['input_lra']}")
    af = loudnorm_filter(meas)

    fonts_dir = "/usr/share/fonts/truetype/dejavu"
    ass_opt = escape_filter_path(str(ass.resolve()))
    fonts = escape_filter_path(fonts_dir) if Path(fonts_dir).is_dir() else ""
    ass_filter = f"ass={ass_opt}" + (f":fontsdir={fonts}" if fonts else "")
    fc = f"[0:v]{ass_filter}[v];[1:a]{af}[a]"
    tmp = out.with_suffix(".encoding.mp4")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-stats",
           *video_in, "-i", str(audio), "-filter_complex", fc,
           "-map", "[v]", "-map", "[a]",
           "-c:v", "libx264", "-preset", "slow", "-crf", str(ap.crf),
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
           "-r", str(config.FPS), "-g", str(config.FPS * 2), "-bf", "2",
           "-color_primaries", "bt709", "-color_trc", "bt709",
           "-colorspace", "bt709",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-t", f"{config.EPISODE_SECONDS:.3f}",
           "-frames:v", str(total),
           "-movflags", "+faststart",
           "-metadata", f"title={config.SERIES_TITLE} - Episode {ep}: {epd['title']}",
           "-metadata", "comment=Hybrid 2D character / 3D set horror series. "
                        "Original score and SFX, English voices, burned captions.",
           str(tmp)]
    print(f"[finalize] encoding ep{ep:02d} ({kind}) -> {out.name}")
    run(cmd, cwd=str(config.ROOT))
    tmp.replace(out)

    sheets = out.parent / "sheets"
    sheets.mkdir(exist_ok=True)
    sheet = sheets / f"ep{ep:02d}_contact.jpg"
    make_contact_sheet(out, sheet, ep)

    meta_dir = Path(ap.meta) if getattr(ap, "meta", None) else out.parent
    rep = qc.check_episode(ep, out, meta_dir, preview=bool(getattr(ap, "preview", False)))
    rep["file"] = str(out)
    rep["size_bytes"] = out.stat().st_size
    rep["sha256"] = sha256_file(out)
    rep["elapsed_s"] = round(time.time() - t0, 1)
    rep["contact_sheet"] = str(sheet)
    rep["crf"] = ap.crf
    rep["loudness_norm"] = {"input": meas, "filter": af}
    rep["preset_input"] = kind
    if ap.report:
        rp = Path(ap.report)
        if rp.suffix == ".json":
            rp = rp.with_name(f"{rp.stem}_ep{ep:02d}.json")
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(rep, indent=2) + "\n")
    else:
        (out.parent / f"report_ep{ep:02d}.json").write_text(
            json.dumps(rep, indent=2) + "\n")
    print(f"[finalize] ep{ep:02d} {rep['verdict']} "
          f"{out.stat().st_size / 1e6:.1f} MB in {rep['elapsed_s']:.0f}s "
          f"({len(rep['failures'])} fail, {len(rep['warnings'])} warn)")
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", default="1")
    ap.add_argument("--segments", default=None)
    ap.add_argument("--segments-root", default=None,
                    help="root containing epNN/segments for --episode all")
    ap.add_argument("--frames", default=None)
    ap.add_argument("--meta", default=None,
                    help="directory holding meta_epNN_sNN.json shot metadata")
    ap.add_argument("--audio", default=None)
    ap.add_argument("--ass", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--out-dir", default=str(config.ROOT / "output" / "final"))
    ap.add_argument("--report", default=None)
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--preview", action="store_true",
                    help="half-res approval cut: resolution is reported as a warning")
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episode == "all" else [
        int(x) for x in args.episode.split(",")]
    reps = []
    for ep in eps:
        if args.episode == "all" and args.segments_root:
            seg = Path(args.segments_root) / f"ep{ep:02d}" / "segments"
            fr = Path(args.segments_root) / f"ep{ep:02d}" / "frames"
            if seg.exists():
                args.segments, args.frames = str(seg), None
            elif fr.exists():
                args.segments, args.frames = None, str(fr)
            else:
                raise SystemExit(f"[finalize] no segments or frames for ep{ep:02d}")
        reps.append(finalize_episode(ep, args))
    failed = [r for r in reps if r["verdict"] == "FAIL"]
    print(f"[finalize] {len(reps) - len(failed)}/{len(reps)} episodes passed QC")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
