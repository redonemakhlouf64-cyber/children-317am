"""Generate the written deliverables from config.py (single source of truth).

Outputs
-------
docs/SERIES_BIBLE.md    world, cast, rules, episode synopses, look and sound
docs/SHOT_LIST.md       every shot with camera, set, cast, FX and dialogue
docs/DIALOGUE_SCRIPT.md full English script grouped by episode and shot
docs/AUDIO_CUES.md      music key/tempo plus every SFX cue with timecode
docs/PRODUCTION_REPORT.md  report populated by the latest benchmark/QC data
                            when present, otherwise an explicit "not yet run"
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

DOCS = config.ROOT / "docs"
OUT = config.ROOT / "output"


def tc(sec: float, base: float = 0.0) -> str:
    t = base + sec
    m = int(t // 60)
    s = t - m * 60
    return f"{m:02d}:{s:05.2f}"


def bible() -> str:
    out = [f"# {config.SERIES_TITLE} - Series Bible", "",
           "Eight connected vertical horror episodes. Hybrid production: illustrated "
           "2D characters composited into fully 3D, physically lit sets. Every "
           "episode is exactly 60.000 s at 1080x1920, 30 fps.", "",
           "## Logline", "",
           "A family moves into 17 Alder Lane. Every night at 3:17 AM the house "
           "counts its children - and one night it counts one too many.", "",
           "## The rules of the house", "",
           "1. At 3:17 AM the house is awake, and it can imitate any voice it has heard.",
           "2. A door that is opened at 3:17 stays open until the house is satisfied.",
           "3. The children can hear the counting before the adults can.",
           "4. Lily is never where the light is; she is where the reflection should be.",
           "5. Dawn breaks the hold - but not the debt.", "",
           "## Cast", ""]
    for key, c in config.CAST.items():
        out += [f"### {c['name']} ({c['kind']}, {c['height_m']:.2f} m)", "",
                f"- Hair: {c['hair_style']} ({c['hair']})",
                f"- Palette: skin {c['skin']}, top {c['top']}, bottom {c['bottom']}, "
                f"accent {c['accent']}",
                f"- Voice: {config.VOICES.get(key, {}).get('voice', 'narrator only')}"
                f" ({config.VOICES.get(key, {}).get('pitch', '')})", ""]
    out += ["## Visual direction", "",
            "- Characters are inked 2D cut-outs with layered hair, clothes and "
            "swap mouths/eyes; they billboard to camera and cast soft contact shadows.",
            "- Sets are true 3D geometry in metres with Principled materials, "
            "practical lights, volumetric fog and wet surfaces.",
            "- Lenses: 24 mm for establishing, 35-50 mm for medium/OTS, 85 mm for "
            "close-ups, 100-135 mm for ECU. Focus pulls motivated by dialogue.",
            "- Grades by episode: " + ", ".join(f"ep{i + 1} {e['grade']}"
                                               for i, e in enumerate(config.EPISODES)) + ".",
            "- The frame is vertical: faces in the upper third, subtitles at y=1536, "
            "96 px side margins.", ""]
    out += ["## Episodes", ""]
    for e in config.EPISODES:
        out += [f"### Episode {e['num']} - {e['title']}", "",
                f"*{e['logline']}*", "",
                f"- Grade: {e['grade']}; music root {e['music']['root']}, "
                f"{e['music']['tempo']} BPM, motif {e['music']['motif']}.",
                f"- {len(e['shots'])} shots, {len(config.lines_for(e['num']))} dialogue lines.",
                f"- Tagline: {e['tagline']}", ""]
        for s in e["shots"]:
            out.append(f"  - `{s['id']}` {s['slug']} ({s['dur']}s) - {s['note']}")
        out.append("")
    out += ["## Sound", "",
            "- Score is original and procedural: detuned pads, music-box motif, "
            "sub thumps and bowed-metal risers, written per episode.",
            "- The mix ducks music under dialogue; loudness is normalised to "
            "-14 LUFS / -1.5 dBTP at delivery.",
            "- Whisper, storm, house and footstep beds are generated from filtered "
            "noise and modal impacts, then placed on the authored cue sheet.",
            ""]
    return "\n".join(out)


def shot_list() -> str:
    out = [f"# {config.SERIES_TITLE} - Shot List", "",
           f"{sum(len(e['shots']) for e in config.EPISODES)} shots, "
           f"8 x 1800 frames, 30 fps, 1080x1920.", ""]
    for e in config.EPISODES:
        out += [f"## Episode {e['num']} - {e['title']} ({e['grade']})", "",
                "| # | id | slug | in | out | dur | set | camera | target | cast | FX |",
                "|---|----|------|----|-----|-----|-----|--------|--------|------|----|"]
        for i, s in enumerate(e["shots"], 1):
            cast = ", ".join(f"{c['who']}:{c['action']}" for c in s["cast"]) or "-"
            out.append(
                f"| {i} | `{s['id']}` | {s['slug']} | {tc(s['start_s'])} | "
                f"{tc(s['end_s'])} | {s['dur']:.1f}s | {s['env']} | {s['cam']} | "
                f"{s['target']} | {cast} | {', '.join(s['fx'])} |")
        out.append("")
    return "\n".join(out)


def script() -> str:
    out = [f"# {config.SERIES_TITLE} - English Script", ""]
    for e in config.EPISODES:
        out += [f"## Episode {e['num']} - {e['title']}", "", f"*{e['logline']}*", ""]
        for s in e["shots"]:
            out += [f"**{s['id']} {s['slug'].replace('_', ' ').title()}** "
                    f"({tc(s['start_s'])}-{tc(s['end_s'])}) - {s['note']}", ""]
            for ln in s["lines"]:
                name = config.CAST.get(ln["speaker"], {}).get(
                    "name", "NARRATOR" if ln["speaker"] == "narrator" else ln["speaker"])
                out.append(f"- **{name.upper()}** ({tc(ln['abs_start'])}): "
                           f"\"{ln['text']}\"")
            if not s["lines"]:
                out.append("- *(silent beat)*")
            out.append("")
        out.append("")
    return "\n".join(out)


def cues() -> str:
    out = [f"# {config.SERIES_TITLE} - Audio Cue Sheet", ""]
    for e in config.EPISODES:
        out += [f"## Episode {e['num']} - {e['title']}", "",
                f"Music: root {e['music']['root']}, {e['music']['tempo']} BPM, "
                f"motif {e['music']['motif']}. Grade {e['grade']}.", "",
                "| time | cue | shot |", "|------|-----|------|"]
        rows = []
        for s in e["shots"]:
            for name, at in s["sfx"]:
                rows.append((s["start_s"] + at, name, s["id"]))
        for t, name, sid in sorted(rows):
            out.append(f"| {tc(t)} | {name} | `{sid}` |")
        out.append("")
    return "\n".join(out)


def report() -> str:
    bench = None
    for p in (OUT / "benchmark" / "benchmark_projected.json",
              OUT / "benchmark" / "benchmark.json"):
        if p.exists():
            try:
                bench = json.loads(p.read_text())
                break
            except Exception:
                pass
    qcs = []
    for p in sorted((OUT / "final").glob("report_ep*.json")):
        try:
            qcs.append(json.loads(p.read_text()))
        except Exception:
            pass
    out = [f"# {config.SERIES_TITLE} - Production Report", "",
           "Status: **pipeline built; episode renders pending/complete as recorded below.**", "",
           "## Specs", "",
           f"- 8 episodes x 60.000 s = 14,400 frames",
           f"- {config.WIDTH}x{config.HEIGHT}, {config.FPS} fps, H.264 High, AAC 192k",
           f"- Presets: " + ", ".join(f"{k} {v[0]}x{v[1]} {v[2]}spp"
                                      for k, v in config.RENDER_PRESETS.items()),
           ""]
    if bench:
        proj = bench.get("projection", {})
        out += ["## Measured render benchmark", "",
                f"- Mean: {bench.get('mean_seconds')} s/frame "
                f"({bench.get('min')}-{bench.get('max')} s) on the runner",
                f"- Preset: {bench.get('preset')} at {bench.get('resolution')}, "
                f"{bench.get('samples')} spp",
                f"- Projection, {proj.get('shards_per_episode')} shards/episode "
                f"({proj.get('frames_per_shard')} frames/job): "
                f"{proj.get('per_episode_wall_hours')} h per episode; "
                f"{proj.get('series_cpu_hours')} CPU-hours for the series; "
                f"{proj.get('series_wall_hours_if_all_8_episodes_render_in_parallel')} h "
                f"if all eight render concurrently.",
                ""]
    else:
        out += ["## Measured render benchmark", "",
                "No benchmark artifact yet. Run the **Render benchmark** workflow; "
                "this section is intentionally not filled with invented numbers.", ""]
    out += ["## QC", ""]
    if qcs:
        out += ["| episode | verdict | loudness | true peak | A/V lag | size |",
                "|---|---|---|---|---|---|"]
        for q in qcs:
            lo = q.get("loudness", {})
            sync = q.get("av_sync", {})
            out.append(f"| {q.get('episode')} | {q.get('verdict')} | "
                       f"{lo.get('integrated_lufs', '-')} LUFS | "
                       f"{lo.get('true_peak_dbtp', '-')} dBTP | "
                       f"{sync.get('lag_ms', '-')} ms | "
                       f"{round(q.get('size_bytes', 0) / 1e6, 1)} MB |")
        out.append("")
    else:
        out += ["No episode QC reports yet (output/final/report_epNN.json).", ""]
    out += ["## What is verified automatically", "",
            "- duration, resolution, fps, frame count, codecs, full decode",
            "- black frames, frozen holds, first-two-second change events",
            "- loudness, true peak, longest silence, dialogue presence per cue",
            "- narration/mix cross-correlation lag, subtitle text and timing",
            "- feet on the floor, cast completeness, camera inside set bounds",
            "- SHA-256 of every delivery file and a contact sheet per episode", ""]
    return "\n".join(out)


def main():
    DOCS.mkdir(exist_ok=True)
    (DOCS / "SERIES_BIBLE.md").write_text(bible(), encoding="utf-8")
    (DOCS / "SHOT_LIST.md").write_text(shot_list(), encoding="utf-8")
    (DOCS / "DIALOGUE_SCRIPT.md").write_text(script(), encoding="utf-8")
    (DOCS / "AUDIO_CUES.md").write_text(cues(), encoding="utf-8")
    (DOCS / "PRODUCTION_REPORT.md").write_text(report(), encoding="utf-8")
    print(f"[docs] wrote 5 documents to {DOCS}")


if __name__ == "__main__":
    main()
