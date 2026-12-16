# THE CHILDREN AT 3:17 AM - Production Report

Status: **pipeline built; episode renders pending/complete as recorded below.**

## Specs

- 8 episodes x 60.000 s = 14,400 frames
- 1080x1920, 30 fps, H.264 High, AAC 192k
- Presets: preview 540x960 4spp, draft 720x1280 8spp, standard 1080x1920 16spp, final 1080x1920 32spp, 4k 2160x3840 32spp, eevee 1080x1920 16spp

## Measured render benchmark

No benchmark artifact yet. Run the **Render benchmark** workflow; this section is intentionally not filled with invented numbers.

## QC

No episode QC reports yet (output/final/report_epNN.json).

## What is verified automatically

- duration, resolution, fps, frame count, codecs, full decode
- black frames, frozen holds, first-two-second change events
- loudness, true peak, longest silence, dialogue presence per cue
- narration/mix cross-correlation lag, subtitle text and timing
- feet on the floor, cast completeness, camera inside set bounds
- SHA-256 of every delivery file and a contact sheet per episode
