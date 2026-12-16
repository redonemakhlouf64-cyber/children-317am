# Render log (measured)

All times are from GitHub Actions run timestamps, UTC. Nothing here is an
estimate unless explicitly labelled "projection".

## 2026-12-16 - benchmark

- Run: `49768924644` (Render benchmark), completed success in **20 min 15 s**
  including Blender install/cache restore, scene build and 8 rendered frames.
- Runner: GitHub `ubuntu-latest`, 4 vCPU (Intel Xeon Platinum 8573C), 16 GB.
- Preset: `final` - 1080x1920, Cycles CPU, 32 spp, OIDN, 4 bounces.
- Shot: EP1 `s01` `house_in_rain` (9.4k rain geometry, fog, lightning).
- Per-frame: **mean 145.851 s**, min 143.683 s, max 147.826 s
  (n=8, after warm-up frame 1; frame-level times 147.72, 144.25, 146.59,
  143.68, 147.83, 147.11, 144.66, 144.97).
- Throughput: 24.7 frames/hour/job.
- Projection, 24 shards/episode (75 frames per job): **3.04 h per episode**,
  583.4 CPU-hours for 14,400 frames. Eight episodes at once would need 192
  concurrent shard runners; with the free-plan 20-job concurrency, expect the
  series to take roughly 29 h of wall time. Each job stays under the 6 h limit
  (3.04 h < 6 h).

## 2026-12-16 - scene smoke gate

- Run: `49786352691` (Scene smoke test), completed success in **9 min 32 s**.
- Built all **89 shots** across 8 episodes, rendered one 540x960 / 4 spp still
  per shot, exported two `.blend` files, reopened one and rendered from it.
- No Blender exceptions; `SMOKE_OK 89`, `BLEND_SMOKE_OK`.

## Bugs found and fixed by the gate

1. stale `Scene` RNA after a second factory reset per shot
2. 2D ambient-light aim (missing Z)
3. `crate()` called with a location tuple instead of x, y
4. `light_point()` called with x, y, z instead of a location tuple
5. hair style read from the body spec instead of the character design
6. ADSR envelope treated seconds as fractions of block length (audio)
7. single-episode narration repairs overwrote the other episodes' lipsync

Regression guards: `tests/test_api_contract.py` checks local and cross-module
call arity and undefined helper names, so these fail in seconds rather than in
a render job.

## Next logged events

Episode renders and their measured per-shard times are appended here after the
first preview and final runs; the production report reads
`output/benchmark/*` and `output/final/report_ep*.json`.
