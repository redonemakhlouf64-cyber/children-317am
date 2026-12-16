"""Export one self-contained .blend per shot for delivery and inspection.

Run inside Blender:
    blender -b --python scripts/export_blend.py -- --episode 1 --preset final \
        --out output/blends
    blender -b --python scripts/export_blend.py -- --episode all

Each file contains the 3D set, the rigged 2D cast, practical lights, effects,
the chosen camera and the render preset, with the scene frame range set to the
shot and a ``shot_notes`` custom property carrying direction metadata.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import config  # noqa: E402


def export_episode(ep: int, preset: str, out: Path, only=None) -> list[Path]:
    import bpy
    import render

    epd = config.EPISODE_BY_NUM[ep]
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for shot in epd["shots"]:
        if only and shot["id"] not in only:
            continue
        scene, update, meta, rp = render.open_shot(ep, shot, preset)
        scene.frame_start = 0
        scene.frame_end = max(1, shot["frames"] - 1)
        scene["episode"] = ep
        scene["episode_title"] = epd["title"]
        scene["shot_id"] = shot["id"]
        scene["shot_slug"] = shot["slug"]
        scene["shot_seconds"] = shot["dur"]
        scene["start_frame_global"] = shot["start_frame"]
        scene["shot_notes"] = shot["note"]
        scene["series"] = config.SERIES_TITLE
        scene["captions_note"] = "Burned captions live in captions/epNN.en.ass"
        update(max(0, shot["frames"] // 10))
        scene.render.filepath = "//frames/f_"
        path = out / f"ep{ep:02d}_{shot['id']}_{shot['slug']}.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path.resolve()),
                                    compress=True)
        config.save_json(path.with_suffix(".meta.json"), meta)
        written.append(path)
        print(f"[blend] {path.name}", flush=True)
    return written


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", default="1")
    ap.add_argument("--preset", default="final",
                    choices=list(config.RENDER_PRESETS))
    ap.add_argument("--out", default=str(config.ROOT / "output" / "blends"))
    ap.add_argument("--shots", default=None)
    args = ap.parse_args(argv)
    eps = list(range(1, 9)) if args.episode == "all" else [
        int(x) for x in args.episode.split(",")]
    only = {s.strip() for s in args.shots.split(",")} if args.shots else None
    all_written = []
    for ep in eps:
        all_written += export_episode(ep, args.preset, Path(args.out), only)
    (Path(args.out) / "README.txt").write_text(
        f"{config.SERIES_TITLE}\n"
        "Self-contained Blender scenes, one per shot. Open a file and press\n"
        "F12 to render the frame under the playhead; the full shot timeline is\n"
        "set (scene.frame_start..frame_end). Narration/lip-sync data lives in\n"
        "narration/lipsync.json - run scripts/render.py from the repo root so\n"
        "the relative path resolves. Cycles CPU is the delivery engine.\n"
        f"Exported {len(all_written)} scenes at preset {args.preset}.\n")
    print(f"[blend] {len(all_written)} files -> {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    sys.exit(main(argv))
