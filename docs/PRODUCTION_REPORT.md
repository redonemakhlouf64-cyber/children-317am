# THE CHILDREN AT 3:17 AM - Production Report

Status: **pipeline built; episode renders pending/complete as recorded below.**

## Specs

- 8 episodes x 60.000 s = 14,400 frames
- 1080x1920, 30 fps, H.264 High, AAC 192k
- Presets: preview 540x960 4spp, draft 720x1280 8spp, standard 1080x1920 16spp, final 1080x1920 32spp, 4k 2160x3840 32spp, eevee 1080x1920 16spp

## Measured render benchmark

- Mean: 145.851 s/frame (143.683-147.826 s) on the runner
- Preset: final at [1080, 1920], 32 spp
- Projection, 24 shards/episode (75 frames/job): 3.04 h per episode; 583.4 CPU-hours for the series; 3.04 h if all eight render concurrently.

## QC

No episode QC reports yet (output/final/report_epNN.json).

## What is verified automatically

- duration, resolution, fps, frame count, codecs, full decode
- black frames, frozen holds, first-two-second change events
- loudness, true peak, longest silence, dialogue presence per cue
- narration/mix cross-correlation lag, subtitle text and timing
- feet on the floor, cast completeness, camera inside set bounds
- SHA-256 of every delivery file and a contact sheet per episode
