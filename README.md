# THE CHILDREN AT 3:17 AM

An eight-episode, connected vertical horror series: **illustrated 2D characters
inside fully 3D, physically lit sets**, 1080 x 1920 at 30 fps, 60.000 seconds
per episode, English voices, original score and sound design, burned-in
captions.

This repository is the production pipeline, not a mock-up: every environment,
prop, light, camera move, mouth shape, sound and caption is generated from
`scripts/config.py`, rendered with Blender (Cycles CPU in CI), mixed with
ffmpeg, passed through automated QC and written as delivery MP4s.

```
EP1 The Knock at 3:17 AM          EP5 The Voice in the Basement
EP2 Someone Is Upstairs           EP6 The House Has No Exit
EP3 The Third Child               EP7 They Know Your Name
EP4 Don't Look Through the Window EP8 3:17 AM - The Final Truth
```

## Delivery contract

| Item | Value |
|---|---|
| Episodes | 8, continuous story |
| Duration | 60.000 s each (1800 frames) |
| Frame | 1080 x 1920 (9:16), 30 fps CFR |
| Video | H.264 High, yuv420p, CRF 17, faststart |
| Audio | AAC 192 kbps, 48 kHz stereo, -14 LUFS / -1.5 dBTP |
| Subtitles | English ASS burned in + SRT sidecar, mobile safe area |
| Master | per-shot `.blend`, scripts, assets, logs, reports |

## Quick start

Local (Linux/macOS with Blender 4.5+ and ffmpeg):

```bash
python scripts/make_narration.py --episodes all        # edge-tts, once
python scripts/make_audio.py --episodes all --stems    # score + SFX + mix
python scripts/make_captions.py --episodes all
python scripts/make_docs.py

# preview one episode end-to-end (CPU)
blender -b --python scripts/render.py -- --episode 1 --preset preview \
  --num-shards 1 --shard-index 0 --out output/ep01/frames \
  --segments output/ep01/segments
python scripts/finalize.py --episode 1 --segments output/ep01/segments \
  --out output/final/children_317am_ep01.mp4
```

Render one shard (what CI does):

```bash
blender -b --python scripts/render.py -- --episode 1 --preset final \
  --num-shards 24 --shard-index 7 --out output/ep01/frames \
  --segments output/ep01/segments --resume
```

Benchmark before promising a schedule:

```bash
blender -b --python scripts/render.py -- --episode 1 --shot s01 \
  --benchmark 8 --preset final --out output/benchmark
```

`benchmark.json` records mean/min/max seconds per frame, resolution, samples and
the runner. Nothing in this repo claims a completion time that was not measured.

## CI workflows

| Workflow | Purpose |
|---|---|
| `Tests` | pure-Python structural/story/caption contracts, captions, manifest |
| `Scene smoke test` | builds all 89 shots, renders one preview still each, exports/reopens a `.blend` |
| `Render benchmark` | times N frames on the runner and projects shard wall time |
| `Episode render` | plan -> 24 shards -> segments -> finalize -> QC -> artifacts |
| `Full series` | matrix of all 8 episodes calling the episode workflow |

Blender is pinned and checksum-verified (`4.5.17`) by
`.github/scripts/install_blender.sh` and cached between jobs. Shards write
contiguous H.264 segments (CRF 14) so artifacts stay small; finalization
concatenates, normalizes loudness, burns captions, encodes the delivery master
and runs QC in one place.

## How the hybrid look is built

- **2D cast** (`scripts/characters.py`): layered vector cut-outs - hair, face,
  brows, eyes, mouth variants, clothing and accessories - assembled on planes,
  billboarded with a Track-To constraint, lit by the 3D scene, tinted per light
  level, with a soft alpha contact shadow. A nested-empty rig drives breathing,
  weight shifts, gestures, head turns, blinking, eye darts and 30 fps mouth
  amplitude from narration RMS. Designs are declared once in `config.CAST` and
  reused in every episode.
- **3D sets** (`scripts/sets.py`): 12 environments (house exterior, garden,
  foyer, hallway, stairs, two bedrooms, kitchen, attic, basement, void hall,
  living room) with real geometry in metres, Principled materials, practical
  lights, wet floors and volumetric atmosphere. Characters stand on z=0.
- **Direction** (`scripts/cinema.py`, `scripts/shots.py`): 15 camera presets
  (establish, medium, close, ECU, low, high, OTS, tracking, push, pull, crane,
  handheld, POV, tilt, orbit, follow) evaluated parametrically per frame with
  DOF, focus pulls and handheld noise; cuts, grades and exposure per shot.
- **FX** (`scripts/fx.py`): rain, heavy rain, fog, dust, lightning, flicker,
  wet surfaces, smoke, reflections, embers, dawn light, ghost wash.
- **Sound** (`scripts/make_audio.py`): procedural score per episode (root,
  tempo and motif), 40+ SFX cues, ambience beds, dialogue ducking, stereo mix.
- **Speech** (`scripts/make_narration.py`): five distinct edge-tts voices,
  time-fitted into authored slots, lipsync envelopes, 60 s timeline.

## QC

`scripts/qc.py` fails an episode on any objective violation:

- resolution, fps, frame count, duration, codecs, pixel format, full decode
- black runs, first-two-second change events, longest silence
- integrated loudness, true peak, dialogue presence in every authored cue
- narration/mix cross-correlation lag under 100 ms
- subtitle canvas, exact text, in-slot timing, safe-area position
- shot metadata completeness, feet within 2 cm of the floor, cast count,
  camera inside set bounds

Outputs: `report_epNN.json`, contact sheet, SHA-256.

## Repository map

```
scripts/config.py          story, cast, 89 shots, dialogue, SFX, presets
scripts/characters.py      layered 2D cast, rig, poses, lipsync
scripts/sets.py            3D environments and materials
scripts/cinema.py          camera presets, easing, DOF, shake
scripts/fx.py              weather, atmosphere, light events
scripts/shots.py           shot assembly, layout, grading
scripts/render.py          plan/shard/stills/storyboard/benchmark/smoke
scripts/make_narration.py  edge-tts, fitting, envelopes, timeline
scripts/make_audio.py      original score, SFX, mix
scripts/make_captions.py   ASS + SRT with mobile safe area
scripts/finalize.py        concat, loudnorm, encode, QC, sheets
scripts/qc.py              automated delivery QC
scripts/export_blend.py    per-shot .blend packages
scripts/make_docs.py       bible, shot list, script, cue sheet, report
tests/                     contracts for plan, story, captions
docs/                      generated written deliverables
narration/                 committed MP3 lines + lipsync.json
captions/                  generated subtitles
audio/                     generated mixes (CI artifacts)
output/                    renders and delivery files (CI artifacts)
```

## Written deliverables

- `docs/SERIES_BIBLE.md` - world, rules, cast, look and sound
- `docs/SHOT_LIST.md` - 89 shots with timecodes, sets, cameras, cast, FX
- `docs/DIALOGUE_SCRIPT.md` - full English script
- `docs/AUDIO_CUES.md` - every cue with timecode
- `docs/PRODUCTION_REPORT.md` - populated from real benchmark and QC artifacts
