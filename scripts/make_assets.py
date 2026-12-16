"""Export the reusable asset library index (cast, environments, presets, cues).

The actual assets are procedural builders in characters.py/sets.py/fx.py plus
the per-shot .blend exports; this manifest makes them discoverable and diffable.

Outputs
-------
assets/cast.json           fixed character designs and voices
assets/environments.json   set keys, marks and lighting bounds
assets/presets.json        render + camera presets
assets/audio_cues.json     every SFX cue name used by the series
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config  # noqa: E402

ASSETS = config.ROOT / "assets"


def main():
    ASSETS.mkdir(exist_ok=True)
    cast = {k: {**v, "voice": config.VOICES.get(k, {})}
            for k, v in config.CAST.items()}
    config.save_json(ASSETS / "cast.json", {
        "series": config.SERIES_TITLE, "cast": cast,
        "design_rule": "Declared once here; every episode reuses the same builders.",
    })
    config.save_json(ASSETS / "environments.json", {
        "environments": config.ENV_MARKS,
        "builder": "scripts/sets.py",
        "units": "metres, floor at z=0",
        "marks": "standing points; stairs marks carry a third surface-height value",
    })
    config.save_json(ASSETS / "presets.json", {
        "render": {k: {"width": v[0], "height": v[1], "samples": v[2],
                       "denoise": v[3], "engine": v[4]}
                   for k, v in config.RENDER_PRESETS.items()},
        "camera": list(config.CAMERA_PRESETS),
        "actions": list(config.ACTIONS),
        "fx": list(config.FX_KEYS) + ["dawn_light"],
    })
    cues = {}
    for e, s in config.all_shots():
        for name, at in s["sfx"]:
            cues.setdefault(name, []).append(
                {"episode": e["num"], "shot": s["id"], "at": at})
    config.save_json(ASSETS / "audio_cues.json", {"cues": cues})
    print(f"[assets] wrote 4 manifests to {ASSETS}")


if __name__ == "__main__":
    main()
