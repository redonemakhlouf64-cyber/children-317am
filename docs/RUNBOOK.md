# Render runbook

Everything below is measured, never assumed. Times are read from
`benchmark.json` and the workflow logs after a real run.

## 0. One-time local preparation

```bash
python scripts/make_narration.py --episodes all     # writes narration/lines/*.mp3
python scripts/make_narration.py --episodes all --offline  # rebuild WAV timeline
python scripts/make_audio.py --episodes all --stems
python scripts/make_captions.py --episodes all
python scripts/make_docs.py
python -m pytest -q tests
```

Commit `narration/lines/*.mp3`, `*.json` and `narration/lipsync.json`; WAVs are
derived and ignored.

## 1. Gate: scene smoke test

Run **Scene smoke test** with `episodes=all`, `preset=preview`,
`render_stills=true`. This builds all 89 shots, renders one still each, exports
two `.blend` files and renders from one of them. Fix any Blender API error here
before spending render time.

Artifacts: `smoke-<run>` (stills, `smoke_report.json`, metadata).

## 2. Benchmark the actual runner

Run **Render benchmark** with `preset=final`, `shot=s01`, `frames=8`,
`shards=24`. Copy `benchmark_projected.json` into `output/benchmark/` locally
and re-run `python scripts/make_docs.py` to refresh the production report.

Check that one shard stays under the 6 h job limit:
`1800 / shards * mean_seconds < 21600`.

If a shard would exceed ~5 h, increase shards (32) or reduce samples.

## 3. Preview one episode end-to-end

Run **Episode render** with `episode=1`, `preset=preview`, `shards=8`,
`save_blend=false`. Download the `episode-1-preview-*` artifact and watch it on
a phone. Check:

- faces readable at arm's length, captions above the player UI
- no floating feet on stairs (EP1 s08, EP2 s03, EP6 s07)
- rain/fog do not swallow the character silhouettes
- dialogue intelligible over score, no clipping
- first two seconds hook

## 4. Final episodes

Run **Episode render** per episode (`preset=final`, `shards=24`, `save_blend`
as needed), or **Full series** for all eight. Each episode produces:

- `children_317am_epNN.mp4` + SHA-256
- `report_epNN.json` (QC checks, loudness, A/V lag)
- contact sheet
- ASS/SRT captions, audio mix
- optional `.blend` package

The finalize job fails the workflow if any hard QC check fails.

## 5. Assemble the release

Download every `episode-N-final-*` artifact, verify `SHA256SUMS.txt`, then:

```bash
gh release create v1.0 \
  output/final/children_317am_ep*.mp4 \
  output/final/report_ep*.json \
  output/final/SHA256SUMS.txt \
  --title "THE CHILDREN AT 3:17 AM" \
  --notes-file docs/PRODUCTION_REPORT.md
```

## Timing rules

- Report production start, per-episode render time, total wall time, and ETA
  only from workflow timestamps (`created_at` / `updated_at` per job) and the
  measured benchmark.
- State the timezone explicitly (e.g. `Africa/Algiers`, UTC+1) and UTC.
- Machine specs come from `hardware.txt` written by the benchmark workflow.
