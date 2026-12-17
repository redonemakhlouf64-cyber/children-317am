"""Blender renderer for "The Children at 3:17 AM".

Usage (inside Blender):
    blender -b --python scripts/render.py -- --episode 1 --preset final \
        --num-shards 12 --shard-index 3 --out output/ep1/frames \
        --segments output/ep1/segments --resume

Modes
-----
--plan N                 split 1800 frames into N contiguous shards (pure Python)
--stills "s01:12,s05:40" render individual shot-local frames
--storyboard             one frame per shot for the visual gate
--benchmark N            time N frames of one shot at this preset, write JSON
--shard-index I ...      render one shard, optionally encode a segment
--bake-all               render every frame of an episode in one process

Segments keep CI artifacts small: each shard is encoded to
``seg_START-END.mp4`` (CRF 14, no audio) which finalize.py concatenates.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import config  # noqa: E402


# ---------------------------------------------------------------------------
# planning (pure Python)
# ---------------------------------------------------------------------------
def shard_range(index: int, num: int, total: int) -> tuple[int, int]:
    index = max(0, min(num - 1, index))
    g0 = int(index * total / num)
    g1 = int((index + 1) * total / num)
    return g0, g1


def frame_segments(g0: int, g1: int, shots):
    segs = []
    for s in shots:
        a = max(g0, s["start_frame"])
        b = min(g1, s["end_frame"])
        if a < b:
            segs.append((s["id"], a - s["start_frame"], b - s["start_frame"]))
    return segs


def build_plan(ep_num: int, num_shards: int, preset: str, plan_out=None,
               matrix_out=None) -> dict:
    ep = config.EPISODE_BY_NUM[ep_num]
    rp = config.render_plan(preset)
    total = ep["frame_count"]
    include = []
    for i in range(num_shards):
        g0, g1 = shard_range(i, num_shards, total)
        segs = frame_segments(g0, g1, ep["shots"])
        include.append({
            "name": f"ep{ep_num}-shard-{i:02d}", "index": i, "start": g0,
            "end": g1, "frames": g1 - g0, "episode": ep_num,
            "segments": [{"shot": sid, "local_start": a, "local_end": b}
                         for sid, a, b in segs],
        })
    plan = {"episode": ep_num, "title": ep["title"], "preset": preset,
            "width": rp["width"], "height": rp["height"],
            "samples": rp["samples"], "fps": rp["fps"],
            "frame_count": total, "duration_seconds": ep["duration_s"],
            "num_shards": num_shards, "shots": ep["shots"], "shards": include}
    if plan_out:
        config.save_json(plan_out, plan)
    if matrix_out:
        config.save_json(matrix_out, {"include": include})
    return plan


# ---------------------------------------------------------------------------
# render setup
# ---------------------------------------------------------------------------
def setup_render(scene, rp, ep_num):
    import bpy
    eng = rp["engine"]
    if eng == "EEVEE":
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except Exception:
            scene.render.engine = "BLENDER_EEVEE"
    else:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        scene.cycles.samples = rp["samples"]
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.02
        scene.cycles.use_denoising = rp["denoise"]
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            scene.cycles.denoising_prefilter = "FAST"
        except Exception:
            pass
        scene.cycles.max_bounces = 4
        scene.cycles.diffuse_bounces = 2
        scene.cycles.glossy_bounces = 2
        scene.cycles.transmission_bounces = 1
        scene.cycles.volume_bounces = 0
        scene.cycles.transparent_max_bounces = 16
        scene.cycles.caustics_reflective = False
        scene.cycles.caustics_refractive = False
        scene.cycles.filter_width = 1.2
        scene.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
        scene.render.use_persistent_data = True
    scene.render.resolution_x = rp["width"]
    scene.render.resolution_y = rp["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = rp["fps"]
    scene.render.fps_base = 1.0
    scene.render.threads_mode = "AUTO"
    scene.render.film_transparent = False
    scene.render.use_file_extension = True
    scene.display_settings.display_device = "sRGB"
    try:
        scene.view_settings.view_transform = "AgX"
    except Exception:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.gamma = 1.0
    setup_compositor(scene)
    return scene


def setup_compositor(scene):
    """Subtle bloom to marry the 2D ink with the 3D light."""
    try:
        scene.use_nodes = True
        nt = scene.node_tree
        nt.nodes.clear()
        rl = nt.nodes.new("CompositorNodeRLayers")
        glare = nt.nodes.new("CompositorNodeGlare")
        try:
            glare.glare_type = "FOG_GLOW"
            glare.quality = "MEDIUM"
            glare.threshold = 0.92
            glare.size = 7
            glare.mix = -0.72
        except Exception:
            pass
        comp = nt.nodes.new("CompositorNodeComposite")
        nt.links.new(rl.outputs["Image"], glare.inputs["Image"])
        nt.links.new(glare.outputs["Image"], comp.inputs["Image"])
    except Exception as e:  # pragma: no cover - cosmetic only
        print(f"[render] compositor skipped: {e}")


def set_output(scene, out_dir: Path):
    scene.render.filepath = str(out_dir / "f_")
    scene.render.image_settings.file_format = "PNG"


# ---------------------------------------------------------------------------
# shot lifecycle
# ---------------------------------------------------------------------------
def _new_scene():
    import draw
    return draw.reset_scene()


def open_shot(ep_num, shot, preset):
    import draw
    import shots as shots_mod
    rp = config.render_plan(preset)
    scene = _new_scene()
    scene.name = f"{shot['id']}_{shot['slug']}"
    draw._STATE["target_scene"] = scene
    scene, update, meta = shots_mod.build(ep_num, shot, scene)
    setup_render(scene, rp, ep_num)
    tiles = os.environ.get("CYCLES_TILE_SIZE")
    return scene, update, meta, rp


def render_frame(scene, path: Path):
    import bpy
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def encode_segment(frames_dir: Path, start: int, end: int, out: Path,
                   fps: int = 30):
    import subprocess
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(fps), "-start_number", str(start),
        "-i", str(frames_dir / "f_%05d.png"),
        "-frames:v", str(end - start),
        "-c:v", "libx264", "-preset", "medium", "-crf", "14",
        "-pix_fmt", "yuv420p", "-an", str(out),
    ]
    subprocess.run(cmd, check=True)
    return out


# ---------------------------------------------------------------------------
# modes
# ---------------------------------------------------------------------------
def run_stills(ep_num, spec, preset, out):
    ep = config.EPISODE_BY_NUM[ep_num]
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    by_shot = {}
    for item in spec.split(","):
        if not item.strip():
            continue
        sid, fr = item.strip().split(":")
        by_shot.setdefault(sid, []).append(int(fr))
    total = 0.0
    for sid, frames in by_shot.items():
        shot = config.shot_by_id(ep_num, sid)
        scene, update, meta, rp = open_shot(ep_num, shot, preset)
        for fr in frames:
            fr = max(0, min(shot["frames"] - 1, fr))
            update(fr)
            path = out_dir / f"still_ep{ep_num}_{sid}_{fr:03d}.png"
            t0 = time.time()
            render_frame(scene, path.resolve())
            dt = time.time() - t0
            total += dt
            print(f"[still] {sid} f={fr} {dt:.1f}s -> {path.name}", flush=True)
        config.save_json(out_dir / f"meta_ep{ep_num}_{sid}.json", meta)
    print(f"[stills] {len(sum(by_shot.values(), []))} frames in {total:.1f}s", flush=True)
    return total


def run_storyboard(ep_num, preset, out, frac=0.5, shots_filter=None):
    ep = config.EPISODE_BY_NUM[ep_num]
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 0.0
    for shot in ep["shots"]:
        if shots_filter and shot["id"] not in shots_filter:
            continue
        fr = int(round((shot["frames"] - 1) * frac))
        scene, update, meta, rp = open_shot(ep_num, shot, preset)
        update(fr)
        path = out_dir / f"sb_ep{ep_num}_{shot['id']}.png"
        t0 = time.time()
        render_frame(scene, path.resolve())
        dt = time.time() - t0
        total += dt
        config.save_json(out_dir / f"meta_ep{ep_num}_{shot['id']}.json", meta)
        print(f"[storyboard] {shot['id']} {dt:.1f}s -> {path.name}", flush=True)
    print(f"[storyboard] done in {total:.1f}s", flush=True)
    return total


def run_benchmark(ep_num, shot_id, count, preset, out):
    shot = config.shot_by_id(ep_num, shot_id)
    scene, update, meta, rp = open_shot(ep_num, shot, preset)
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    times = []
    frames = [int((i + 0.5) * shot["frames"] / count) for i in range(count)]
    for i, fr in enumerate(frames):
        update(fr)
        path = out_dir / f"bench_{i:03d}.png"
        t0 = time.time()
        render_frame(scene, path.resolve())
        dt = time.time() - t0
        times.append(dt)
        print(f"[bench] frame {fr} {dt:.2f}s", flush=True)
    mean = sum(times) / len(times)
    data = {"episode": ep_num, "shot": shot_id, "frames": count,
            "mean_seconds": round(mean, 3), "min": round(min(times), 3),
            "max": round(max(times), 3), "times": [round(t, 3) for t in times],
            "preset": preset, "resolution": [rp["width"], rp["height"]],
            "samples": rp["samples"],
            "frames_per_hour_per_job": round(3600.0 / mean, 1),
            "meta": meta}
    config.save_json(out_dir / "benchmark.json", data)
    print(json.dumps({k: v for k, v in data.items() if k != "meta"}, indent=2))
    return data


def run_shard(ep_num, index, num, preset, out, segments=None, resume=False,
              shots_filter=None, time_budget=None):
    ep = config.EPISODE_BY_NUM[ep_num]
    rp = config.render_plan(preset)
    g0, g1 = shard_range(index, num, ep["frame_count"])
    segs = frame_segments(g0, g1, ep["shots"])
    frames_dir = Path(out)
    frames_dir.mkdir(parents=True, exist_ok=True)
    t_all = time.time()
    rendered = skipped = 0
    for sid, a, b in segs:
        if shots_filter and sid not in shots_filter:
            continue
        shot = config.shot_by_id(ep_num, sid)
        todo = []
        for lf in range(a, b):
            gf = shot["start_frame"] + lf
            target = frames_dir / f"f_{gf:05d}.png"
            if resume and target.exists() and target.stat().st_size > 4000:
                skipped += 1
            else:
                todo.append((lf, gf, target))
        if not todo:
            print(f"[shard {index}] {sid}: {b - a} frames present, skipping build",
                  flush=True)
            continue
        scene, update, meta, _ = open_shot(ep_num, shot, preset)
        print(f"[shard {index}] {sid}: {len(todo)} frames", flush=True)
        timed_out = False
        try:
            for n, (lf, gf, target) in enumerate(todo):
                update(lf)
                t0 = time.time()
                render_frame(scene, target.resolve())
                rendered += 1
                if n % 10 == 0 or n == len(todo) - 1:
                    el = time.time() - t_all
                    print(f"[shard {index}] {sid} f={lf} g={gf} "
                          f"{time.time() - t0:.1f}s  total {rendered} frames, "
                          f"avg {el / max(1, rendered):.1f}s/frame", flush=True)
                if time_budget and (time.time() - t_all) > time_budget:
                    print(f"[shard {index}] time budget hit at frame {gf}; resume later",
                          flush=True)
                    timed_out = True
                    break
        finally:
            # update() fills camera/feet samples in place, so the metadata
            # must be written after the frames have been posed.
            config.save_json(frames_dir / f"meta_ep{ep_num}_{sid}.json", meta)
        if timed_out:
            break
    seg_path = None
    if segments:
        missing = [gf for gf in range(g0, g1)
                   if not (frames_dir / f"f_{gf:05d}.png").exists()]
        if missing:
            print(f"[shard {index}] NOT encoding segment: {len(missing)} frames "
                  f"missing (first {missing[0]})", flush=True)
        else:
            seg_path = Path(segments) / f"seg_{g0:05d}-{g1:05d}.mp4"
            encode_segment(frames_dir, g0, g1, seg_path)
            print(f"[shard {index}] segment {seg_path.name} "
                  f"({seg_path.stat().st_size / 1e6:.1f} MB)", flush=True)
    info = {"episode": ep_num, "shard": index, "start": g0, "end": g1,
            "rendered": rendered, "skipped": skipped,
            "seconds": round(time.time() - t_all, 1), "preset": preset,
            "segment": str(seg_path) if seg_path else None,
            "samples": rp["samples"]}
    config.save_json(frames_dir / f"manifest_shard_{index:02d}.json", info)
    print(f"[shard {index}] DONE {info}", flush=True)
    return info


def run_bake_all(ep_num, preset, out, resume=False, segments=None):
    ep = config.EPISODE_BY_NUM[ep_num]
    frames_dir = Path(out)
    frames_dir.mkdir(parents=True, exist_ok=True)
    total = 0
    for shot in ep["shots"]:
        todo = []
        for lf in range(shot["frames"]):
            gf = shot["start_frame"] + lf
            target = frames_dir / f"f_{gf:05d}.png"
            if resume and target.exists() and target.stat().st_size > 4000:
                continue
            todo.append((lf, gf, target))
        if not todo:
            continue
        scene, update, meta, _ = open_shot(ep_num, shot, preset)
        for lf, gf, target in todo:
            update(lf)
            render_frame(scene, target.resolve())
            total += 1
            if total % 15 == 0:
                print(f"[bake] {shot['id']} g={gf} ({total} frames)", flush=True)
    print(f"[bake] episode {ep_num} done: {total} frames", flush=True)
    return total


def run_smoke(ep_num, preset, out, render_one=False, shots_filter=None):
    """Build every shot (no render) and optionally render a single frame.

    This is the cheapest gate that still exercises the full scene graph:
    set geometry, cast rig, materials, lights, effects and camera presets.
    """
    eps = list(range(1, 9)) if ep_num == 0 else [ep_num]
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    t_all = time.time()
    report = {"preset": preset, "shots": []}
    for ep in eps:
        epd = config.EPISODE_BY_NUM[ep]
        for shot in epd["shots"]:
            if shots_filter and shot["id"] not in shots_filter:
                continue
            t0 = time.time()
            scene, update, meta, rp = open_shot(ep, shot, preset)
            update(0)
            update(max(1, shot["frames"] // 2))
            build_s = time.time() - t0
            render_s = None
            if render_one:
                path = out_dir / f"smoke_ep{ep:02d}_{shot['id']}.png"
                t1 = time.time()
                render_frame(scene, path.resolve())
                render_s = round(time.time() - t1, 2)
            config.save_json(out_dir / f"meta_ep{ep}_"
                             f"{shot['id']}.json", meta)
            report["shots"].append({"episode": ep, "shot": shot["id"],
                                    "env": shot["env"], "cast":
                                    len(shot.get("cast", [])),
                                    "build_s": round(build_s, 2),
                                    "render_s": render_s})
            print(f"[smoke] ep{ep:02d} {shot['id']} {shot['slug']} "
                  f"build {build_s:.1f}s"
                  + (f" render {render_s:.1f}s" if render_s else ""), flush=True)
            count += 1
    report["total_shots"] = count
    report["seconds"] = round(time.time() - t_all, 1)
    config.save_json(out_dir / "smoke_report.json", report)
    print(f"[smoke] {count} shots OK in {report['seconds']}s", flush=True)
    return report


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", type=int, default=1, choices=range(0, 9))
    ap.add_argument("--preset", default="preview",
                    choices=list(config.RENDER_PRESETS))
    ap.add_argument("--out", default=None)
    ap.add_argument("--segments", default=None)
    ap.add_argument("--plan", type=int, default=0)
    ap.add_argument("--plan-out", default=None)
    ap.add_argument("--matrix-out", default=None)
    ap.add_argument("--stills", default=None)
    ap.add_argument("--storyboard", action="store_true")
    ap.add_argument("--storyboard-frac", type=float, default=0.5)
    ap.add_argument("--benchmark", type=int, default=0)
    ap.add_argument("--shot", default="s01")
    ap.add_argument("--shots", default=None)
    ap.add_argument("--num-shards", type=int, default=1)
    ap.add_argument("--shard-index", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--bake-all", action="store_true")
    ap.add_argument("--time-budget", type=float, default=None)
    ap.add_argument("--save-blend", default=None)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--smoke-render", action="store_true",
                    help="also render one preview frame per shot")
    args = ap.parse_args(argv)

    if args.plan:
        plan = build_plan(args.episode, args.plan, args.preset, args.plan_out,
                          args.matrix_out)
        print(f"[plan] ep{args.episode} {plan['num_shards']} shards, "
              f"{plan['frame_count']} frames, {plan['width']}x{plan['height']} "
              f"@ {plan['fps']} fps, {plan['samples']} spp", flush=True)
        return 0

    out = args.out or f"output/ep{args.episode}/frames"
    shots_filter = ({s.strip() for s in args.shots.split(",") if s.strip()}
                    if args.shots else None)
    if args.smoke:
        run_smoke(args.episode, args.preset, out, args.smoke_render,
                  shots_filter)
    elif args.stills:
        run_stills(args.episode, args.stills, args.preset, out)
    elif args.storyboard:
        run_storyboard(args.episode, args.preset, out, args.storyboard_frac,
                       shots_filter)
    elif args.benchmark:
        run_benchmark(args.episode, args.shot, args.benchmark, args.preset, out)
    elif args.bake_all:
        run_bake_all(args.episode, args.preset, out, args.resume, args.segments)
    else:
        run_shard(args.episode, args.shard_index, args.num_shards, args.preset,
                  out, args.segments, args.resume, shots_filter,
                  args.time_budget)
    return 0


if __name__ == "__main__":
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else argv[1:]
    sys.exit(main(argv))
