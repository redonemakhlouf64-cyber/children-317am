"""Regression guards for SHOT_PATCHES direction overrides.

Several direction patches replace the whole per-shot patch dict.  When a
later pass forgot to repeat the ``cast`` list from an earlier pass the
characters silently vanished from the shot (Lily at the window, Lily in the
basement, Sami on the stairs).  These tests pin the cast of every patched
shot that relies on a patch for its characters.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import config  # noqa: E402


# shot -> cast members that MUST be present at runtime
EXPECTED_CAST = {
    (1, "s11"): {"lily"},
    (4, "s02"): {"lily"},
    (4, "s11"): {"lily"},
    (5, "s04"): {"sami"},
    (5, "s10"): {"lily"},
    (7, "s04"): {"sami"},
    (8, "s02"): {"mira"},
    (8, "s08"): {"mira", "noor", "sami"},
    (8, "s12"): {"lily"},
}


def _shot(ep, sid):
    return next(s for s in config.EPISODE_BY_NUM[ep]["shots"] if s["id"] == sid)


def test_patched_shots_keep_their_cast():
    for (ep, sid), who in EXPECTED_CAST.items():
        shot = _shot(ep, sid)
        got = {c["who"] for c in shot.get("cast", [])}
        missing = who - got
        assert not missing, f"ep{ep} {sid}: missing cast {sorted(missing)}"


def test_window_figures_sit_in_front_of_the_window():
    for ep, sid, mark in ((1, "s11", "window_up"),
                          (8, "s12", "window_up"),
                          (4, "s11", "window_face")):
        shot = _shot(ep, sid)
        cast = shot["cast"]
        assert cast[0]["at"] == mark
        aim = shot["cam_opts"]["aim"]
        # aim must be pulled from the window to the figure's own x position
        assert abs(aim[0]) < 3.0 and aim[2] > 0.95
        assert shot["cam_opts"]["lens"] <= 45


def test_basement_drain_ecu_has_no_giant_smoke_quads():
    shot = _shot(5, "s07")
    assert "smoke" not in shot.get("fx", ())


def test_kitchen_table_mark_sits_in_front_of_tabletop():
    # characters are 2D standees: seated figures must not intersect the 3D
    # table box (table spans y 0.9 .. 1.9 around y=1.4)
    mark = config.ENV_MARKS["kitchen"]["table"]
    assert mark[1] < 0.85
