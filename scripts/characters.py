"""Illustrated 2D cast for "The Children at 3:17 AM".

Characters are hand-built from layered vector shapes (``draw.*``) on
camera-facing planes and rigged with nested empties, exactly in the spirit of
classic cut-out animation - but they live *inside* the 3D sets: the root sits
on the floor, a Track-To constraint keeps the illustration square to the
lens, and a soft alpha ellipse grounds the feet with a contact shadow.

Rig
---
``root`` (feet, world position, billboard constraint)
  ``yaw``   (mirror / left-right facing)
    ``hips`` (bob, weight shift)
      ``torso`` (lean, breath)
        ``head``  (head tilt, eye rig, brows, mouth variants)
        ``arm_l`` / ``arm_r`` -> ``fore_l`` / ``fore_r`` -> hand
      ``thigh_l`` / ``thigh_r`` -> ``shin_l`` / ``shin_r``

All local units assume a 2.60-unit character; ``root.scale`` converts to the
character's real height in metres so feet contact the 3D floor exactly.

Facial animation is variant swapping (mouths, closed eyes, blink lids) plus
transforms (iris dart, brow angle, jaw scale).  ``update_expression`` is
designed to be called once per rendered frame - it never creates objects.
"""
from __future__ import annotations

import math

from config import CAST
from draw import (arc, circle, ellipse, empty, layer, line, next_z, poly,
                  rect, rrect)

# ---------------------------------------------------------------------------
# palette utilities
# ---------------------------------------------------------------------------
LEVELS = {
    # name        brightness  tint colour  tint amount
    "warm":       (1.00, "#FFD9A8", 0.10),
    "neutral":    (0.95, "#FFFFFF", 0.00),
    "night":      (0.66, "#9FB4D8", 0.22),
    "cold":       (0.56, "#8FA8CF", 0.30),
    "dark":       (0.40, "#7C90B4", 0.34),
    "sick":       (0.62, "#B7C4A8", 0.22),
    "amber":      (0.78, "#F0C489", 0.18),
    "dawn":       (1.02, "#FFD2A0", 0.12),
}

INK = "#15100F"
INK_SOFT = "#2A211F"
WHITE = "#FBF6EC"


def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c * 255))):02X}" for c in rgb)


def _mix(a, b, t):
    ra, rb = _hex_to_rgb(a), _hex_to_rgb(b)
    return _rgb_to_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def shade(color: str, level: str = "night", lift: float = 0.0) -> str:
    """Bring a character colour into the scene's light so 2D and 3D agree."""
    bright, tint, amount = LEVELS[level]
    c = _mix(color, tint, amount)
    r, g, b = _hex_to_rgb(c)
    k = min(1.0, bright + lift)
    return _rgb_to_hex((min(1.0, r * k + 0.012), min(1.0, g * k + 0.014),
                        min(1.0, b * k + 0.02)))


# ---------------------------------------------------------------------------
# proportions
# ---------------------------------------------------------------------------
SPECS = {
    "adult": dict(head_rx=0.185, head_ry=0.235, head_cy=2.315, neck=0.10,
                  shoulder_y=2.055, shoulder_x=0.235, hip_y=1.255,
                  torso_w=0.62, torso_h=0.83, arm_len=0.62, arm_w=0.115,
                  leg_len=1.20, leg_w=0.145, eye_dx=0.072, eye_y=0.045,
                  brow_y=0.115, mouth_y=-0.085, nose_y=-0.025),
    "child": dict(head_rx=0.225, head_ry=0.265, head_cy=2.275, neck=0.07,
                  shoulder_y=1.975, shoulder_x=0.215, hip_y=1.16,
                  torso_w=0.56, torso_h=0.78, arm_len=0.55, arm_w=0.115,
                  leg_len=1.10, leg_w=0.15, eye_dx=0.088, eye_y=0.045,
                  brow_y=0.125, mouth_y=-0.095, nose_y=-0.03),
}

HAIR_STYLES = ("bun", "curls", "short", "wet_long")


# ---------------------------------------------------------------------------
# small drawing helpers (all parent-local)
# ---------------------------------------------------------------------------
def _soft_ellipse(name, x, y, rx, ry, color, alpha=0.25, parent=None, z=None):
    return ellipse(name, x, y, rx, ry, color, alpha=alpha, parent=parent,
                   z=z if z is not None else next_z(), seg=40)


def _tapered(name, x0, y0, x1, y1, w0, w1, color, parent=None, z=None):
    """A tapered limb segment from (x0,y0) to (x1,y1)."""
    dx, dy = x1 - x0, y1 - y0
    ln = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / ln, dx / ln
    pts = [(x0 + nx * w0, y0 + ny * w0), (x1 + nx * w1, y1 + ny * w1),
           (x1 - nx * w1, y1 - ny * w1), (x0 - nx * w0, y0 - ny * w0)]
    return poly(name, pts, color, z=z if z is not None else next_z(),
                parent=parent)


def _stroke(name, pts, width, color, parent=None, z=None, alpha=1.0, cyclic=False):
    return line(name, pts, width, color, z=z if z is not None else next_z(),
                parent=parent, alpha=alpha, cyclic=cyclic, res=2)


def _face_outline(cx, cy, rx, ry, n=34):
    """A softly pointed face: wide cranium, narrower jaw, small chin."""
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        sx, sy = math.cos(a), math.sin(a)
        taper = 1.0
        if sy < 0:
            taper = 1.0 - 0.26 * (-sy) ** 1.35
        pts.append((cx + sx * rx * taper, cy + sy * ry))
    return pts


# ---------------------------------------------------------------------------
# head
# ---------------------------------------------------------------------------
MOUTHS = ("closed", "small", "wide", "scream", "frown", "smile", "grit")


def _mouth_shapes(parent, z0, skin, lips, ink, s):
    """Build every mouth variant once; show exactly one per frame."""
    made = {}
    my = s["mouth_y"]
    lw = 0.052 if s["head_rx"] < 0.2 else 0.058

    def add(name, obj):
        made[name] = obj

    # closed: two soft lip lines with a tiny dent
    add("closed", poly(f"mouth_closed", [
        (-lw, my + 0.006), (lw, my + 0.004), (lw * 0.5, my - 0.014),
        (-lw * 0.45, my - 0.013)], lips, parent=parent, z=z0 + next_z()))
    add("smile", _stroke("mouth_smile", [
        (-lw, my + 0.008), (-lw * 0.45, my - 0.028), (0, my - 0.036),
        (lw * 0.45, my - 0.028), (lw, my + 0.008)], 0.019, lips, parent=parent,
        z=z0 + next_z()))
    add("frown", _stroke("mouth_frown", [
        (-lw, my - 0.024), (-lw * 0.4, my + 0.014), (0, my + 0.02),
        (lw * 0.4, my + 0.014), (lw, my - 0.024)], 0.02, lips, parent=parent,
        z=z0 + next_z()))
    # small open mouth
    add("small", ellipse("mouth_small", 0, my - 0.006, lw * 0.55, 0.028,
                         "#3B171A", parent=parent, seg=24,
                         z=z0 + next_z()))
    # wide open (speaking)
    mw = ellipse("mouth_wide", 0, my - 0.012, lw * 0.92, 0.055, "#2E1114",
                 parent=parent, seg=26, z=z0 + next_z())
    add("wide", mw)
    tongue = ellipse("mouth_wide_tongue", 0, my - 0.045, lw * 0.55, 0.022,
                     "#8E4348", parent=parent, seg=22, z=z0 + next_z())
    teeth = rrect("mouth_wide_teeth", 0, my + 0.036, lw * 1.55, 0.020, 0.006,
                  "#EFE6DA", parent=parent, z=z0 + next_z())
    add("wide_extra", [tongue, teeth])
    # scream: taller, rounded
    scr = ellipse("mouth_scream", 0, my - 0.02, lw * 0.82, 0.082, "#210C10",
                  parent=parent, seg=26, z=z0 + next_z())
    add("scream", scr)
    add("scream_extra", [
        ellipse("scream_tongue", 0, my - 0.075, lw * 0.50, 0.028, "#7E3A40",
                parent=parent, seg=22, z=z0 + next_z()),
        rrect("scream_teeth", 0, my + 0.043, lw * 1.3, 0.016, 0.005, "#E9E0D4",
              parent=parent, z=z0 + next_z()),
    ])
    # gritted teeth (fear)
    add("grit", rrect("mouth_grit", 0, my - 0.012, lw * 1.9, 0.042, 0.012,
                      "#3A1A1D", parent=parent, z=z0 + next_z()))
    add("grit_extra", rrect("mouth_grit_teeth", 0, my - 0.006, lw * 1.7, 0.018,
                            0.005, "#E6DDD1", parent=parent, z=z0 + next_z()))
    return made


def _head(c, s, skin, skin_shade, hair, hair_dark, eye_col, lips, ink):
    head = empty(f"{c}_head", 0, s["head_cy"] - s["hip_y"], 0, parent=c["torso"])
    c["head"] = head
    z0 = 0.30
    rx, ry = s["head_rx"], s["head_ry"]

    with layer(z0):
        # back hair mass (behind everything)
        style = c["def"]["hair_style"]
        if style == "bun":
            ellipse("hair_bun", 0, 0.085, rx * 0.62, rx * 0.55, hair_dark,
                    parent=head, seg=36)
            ellipse("hair_bun_hi", -0.02, 0.10, rx * 0.30, rx * 0.20,
                    _mix(hair_dark, "#5A4740", 0.35), parent=head, seg=28)
            poly("hair_back", [
                (-rx * 1.02, 0.02), (-rx * 1.08, -0.10), (-rx * 0.80, -0.20),
                (rx * 0.80, -0.20), (rx * 1.08, -0.10), (rx * 1.02, 0.02)],
                hair_dark, parent=head)
        elif style == "curls":
            for i, (dx, dy, r) in enumerate([(-0.16, 0.06, 0.13), (0.16, 0.05, 0.14),
                                             (0.0, 0.13, 0.15), (-0.13, -0.09, 0.10),
                                             (0.14, -0.08, 0.11), (0.0, -0.15, 0.07)]):
                ellipse(f"curl_{i}", dx, dy, r, r * 0.92, hair_dark, parent=head,
                        seg=28)
        elif style == "short":
            poly("hair_back", [
                (-rx, 0.03), (-rx * 0.9, -0.13), (rx * 0.9, -0.13),
                (rx, 0.03)], hair_dark, parent=head)
        else:  # wet_long
            pts = [(-rx * 0.96, 0.02)]
            for i in range(9):
                t = i / 8
                pts.append((-rx * (1.0 + 0.22 * math.sin(t * 7)), -0.28 - t * 1.05))
            pts += [(rx * (1.0 + 0.20 * math.sin(0.8)), -1.30),
                    (rx * 1.0, -0.10), (rx * 0.96, 0.02)]
            poly("hair_back_long", pts, hair_dark, parent=head)
            for i in range(4):
                x = -rx * 0.75 + i * rx * 0.5
                _stroke(f"hair_wet_{i}", [(x, -0.1), (x * 1.1, -0.7), (x * 1.2, -1.25)],
                        0.012, _mix(hair_dark, "#8FA6A0", 0.22), parent=head,
                        alpha=0.85)

        # ears
        for side in (-1, 1):
            ellipse(f"ear_{side}", side * rx * 0.98, -0.01, 0.036, 0.058,
                    skin_shade, parent=head, seg=24)
            arc(f"ear_in_{side}", side * rx * 0.98, -0.01, 0.022, -70, 110,
                0.008, _mix(skin_shade, ink, 0.35), parent=head, ry=0.038)

        # face
        poly("face", _face_outline(0, 0, rx, ry), skin, parent=head)
        # jaw shading
        _soft_ellipse("jaw_shade", 0, -ry * 0.52, rx * 0.62, ry * 0.26,
                      skin_shade, alpha=0.35, parent=head)

        # eyes
        ex = s["eye_dx"]
        ey = s["eye_y"]
        eye_rx, eye_ry = (0.062, 0.043) if rx < 0.2 else (0.068, 0.048)
        c["eyes"] = {}
        for side, tag in ((-1, "l"), (1, "r")):
            cx = side * ex
            white = ellipse(f"eye_white_{tag}", cx, ey, eye_rx, eye_ry, WHITE,
                            parent=head, seg=30)
            iris = circle(f"iris_{tag}", cx, ey, eye_ry * 0.82, eye_col,
                          parent=head, seg=26)
            pupil = circle(f"pupil_{tag}", cx, ey, eye_ry * 0.38, "#0B0908",
                           parent=head, seg=22)
            hi = circle(f"eye_hi_{tag}", cx - eye_rx * 0.26, ey + eye_ry * 0.30,
                        eye_ry * 0.22, "#FFFFFF", parent=head, seg=16, alpha=0.92)
            lash = arc(f"lash_{tag}", cx, ey + eye_ry * 0.30, eye_rx * 1.02, 8, 172,
                       0.016, ink, parent=head, ry=eye_ry * 0.95)
            lash2 = line(f"lash_out_{tag}", [
                (cx + side * eye_rx * 0.92, ey + eye_ry * 0.55),
                (cx + side * eye_rx * 1.22, ey + eye_ry * 0.80)],
                0.012, ink, parent=head)
            c["eyes"][tag] = {"white": white, "iris": iris, "pupil": pupil,
                              "hi": hi, "lash": lash, "lash2": lash2,
                              "cx": cx, "cy": ey, "rx": eye_rx, "ry": eye_ry}
            # closed-eye arc, hidden by default
            closed = arc(f"eye_closed_{tag}", cx, ey, eye_rx * 0.98, 200, 340,
                         0.017, ink, parent=head, ry=eye_ry * 0.55)
            closed.hide_render = True
            closed.hide_viewport = True
            c["eyes"][tag]["closed"] = closed
            # blink lid: skin shape scaling down from the top
            lid = rrect(f"eye_lid_{tag}", 0, ey + eye_ry * 1.05, eye_rx * 2.3,
                        eye_ry * 2.1, 0.02, skin, parent=head)
            lid.hide_render = True
            lid.hide_viewport = True
            c["eyes"][tag]["lid"] = lid

        # brows
        c["brows"] = {}
        for side, tag in ((-1, "l"), (1, "r")):
            bx = side * ex * 1.02
            by = s["brow_y"]
            b = empty(f"brow_{tag}", bx, by, 0, parent=head)
            _stroke(f"brow_line_{tag}", [(-0.045, 0.0), (-0.01, 0.012),
                                          (0.043, -0.004)], 0.017, hair_dark,
                    parent=b)
            c["brows"][tag] = b

        # nose + mouth + blush
        arc("nose", 0, s["nose_y"] - 0.01, 0.028, 250, 330, 0.011,
            _mix(skin_shade, ink, 0.42), parent=head, ry=0.030)
        _soft_ellipse("nose_shadow", 0.012, s["nose_y"] - 0.02, 0.026, 0.018,
                      skin_shade, alpha=0.30, parent=head)
        c["mouths"] = _mouth_shapes(head, 0.30, skin, lips, ink, s)
        for side in (-1, 1):
            _soft_ellipse(f"blush_{side}", side * rx * 0.62, -0.055, rx * 0.22,
                          ry * 0.16, "#D9807A", alpha=0.20, parent=head)

        # front hair
        if style == "bun":
            poly("hair_front", [
                (-rx * 1.03, 0.06), (-rx * 0.98, ry * 0.62), (-rx * 0.60, ry * 0.92),
                (0, ry * 1.04), (rx * 0.56, ry * 0.94), (rx * 0.99, ry * 0.60),
                (rx * 1.02, 0.10), (rx * 0.72, ry * 0.52), (rx * 0.20, ry * 0.62),
                (-rx * 0.30, ry * 0.58)], hair, parent=head)
            _stroke("hair_part", [(0.01, ry * 0.68), (0.015, ry * 0.95)],
                    0.012, hair_dark, parent=head, alpha=0.7)
        elif style == "curls":
            for i, (dx, dy, r) in enumerate([(-0.12, 0.16, 0.115), (0.03, 0.19, 0.12),
                                             (0.15, 0.13, 0.105), (-0.20, 0.05, 0.075)]):
                ellipse(f"front_curl_{i}", dx, dy, r, r * 0.9, hair, parent=head,
                        seg=26)
        elif style == "short":
            poly("hair_front", [
                (-rx * 1.02, 0.04), (-rx * 0.98, ry * 0.66), (-rx * 0.4, ry * 0.96),
                (rx * 0.45, ry * 0.98), (rx * 0.99, ry * 0.68), (rx * 1.0, 0.06),
                (rx * 0.82, ry * 0.44), (rx * 0.30, ry * 0.50), (-rx * 0.2, ry * 0.42),
                (-rx * 0.8, ry * 0.48)], hair, parent=head)
        else:  # wet_long: centre parting, strands over the face
            poly("hair_front", [
                (-rx * 1.0, 0.10), (-rx * 1.04, ry * 0.70), (-rx * 0.52, ry * 0.95),
                (0, ry * 0.78), (rx * 0.52, ry * 0.95), (rx * 1.04, ry * 0.70),
                (rx * 1.0, 0.10), (rx * 0.62, ry * 0.40), (rx * 0.18, ry * 0.30),
                (-rx * 0.22, ry * 0.34), (-rx * 0.66, ry * 0.44)], hair_dark,
                parent=head)
            for i in range(3):
                x = -0.10 + i * 0.10
                _stroke(f"face_strand_{i}", [(x, ry * 0.75), (x * 1.1, ry * 0.1),
                                              (x * 1.25, -0.18)], 0.010,
                        hair_dark, parent=head, alpha=0.9)
        # thin rim light on the camera-left silhouette
        arc("rim_light", 0, 0, rx * 1.05, 96, 186, 0.010,
            _mix(skin, "#BFD2E8", 0.65), parent=head, alpha=0.55, ry=ry * 1.02)

    return head


# ---------------------------------------------------------------------------
# body
# ---------------------------------------------------------------------------
def build(who: str, x: float, y: float, scene, level: str = "night",
          facing: float = 0.0, zbase: float = 0.0):
    """Instantiate one character at world (x, y) with feet on the floor."""
    cdef = CAST[who]
    s = dict(SPECS[cdef["kind"]])
    skin = shade(cdef["skin"], level)
    skin_shade = shade(cdef["skin_shade"], level)
    hair = shade(cdef["hair"], level)
    hair_dark = shade(_mix(cdef["hair"], "#000000", 0.35), level)
    top = shade(cdef["top"], level)
    top_dark = shade(cdef["top_dark"], level)
    bottom = shade(cdef["bottom"], level)
    shoes = shade(cdef["shoes"], level)
    accent = shade(cdef["accent"], level)
    eye_col = shade(cdef["eye"], level, lift=0.02)
    lips = shade(cdef["lips"], level)
    ink = shade(INK, level, lift=0.0)

    root = empty(f"{who}_root", x, y, zbase)
    root.empty_display_size = 0.2
    yaw = empty(f"{who}_yaw", 0, 0, 0, parent=root)
    if abs(facing) > 90:
        yaw.scale.x = -1.0
    hips = empty(f"{who}_hips", 0, s["hip_y"], 0, parent=yaw)
    torso = empty(f"{who}_torso", 0, 0, 0, parent=hips)

    c = {"who": who, "def": cdef, "spec": s, "root": root, "yaw": yaw,
         "hips": hips, "torso": torso, "height": cdef["height_m"],
         "level": level, "ink": ink, "props": {}, "zbase": zbase}
    torso_scale = cdef["height_m"] / 2.60
    # Mirroring happens on ``yaw`` so the root axis, shadow and floor contact
    # stay untouched.
    root.scale = (torso_scale, torso_scale, torso_scale)

    # ---------------- legs ----------------
    c["legs"] = {}
    leg_w = s["leg_w"]
    thigh_len = s["leg_len"] * 0.52
    shin_len = s["leg_len"] * 0.48
    for side, tag in ((-1, "l"), (1, "r")):
        hx = side * (leg_w * 1.15)
        thigh = empty(f"{who}_thigh_{tag}", hx, 0, 0, parent=hips)
        with layer(0.02):
            _tapered(f"{who}_thigh_mesh_{tag}", 0, 0.02, 0, -thigh_len, leg_w,
                     leg_w * 0.82, bottom, parent=thigh)
            _stroke(f"{who}_thigh_out_{tag}", [(side * leg_w, 0.03),
                                                (side * leg_w * 0.9, -thigh_len)],
                    0.008, ink, parent=thigh, alpha=0.55)
        knee = empty(f"{who}_knee_{tag}", 0, -thigh_len, 0, parent=thigh)
        with layer(0.01):
            _tapered(f"{who}_shin_mesh_{tag}", 0, 0, 0, -shin_len, leg_w * 0.82,
                     leg_w * 0.55, bottom if cdef["kind"] == "adult" else skin,
                     parent=knee)
            # shoe: toe points toward camera-left/right by side
            toe = 0.06 if tag == "l" else -0.06
            rrect(f"{who}_shoe_{tag}", toe, -shin_len - 0.035, 0.19, 0.085, 0.03,
                  shoes, parent=knee)
            _stroke(f"{who}_shoe_toe_{tag}",
                    [(side * 0.09, -shin_len - 0.075),
                     (side * 0.19, -shin_len - 0.065)], 0.008, ink,
                    parent=knee, alpha=0.5)
        c["legs"][tag] = {"thigh": thigh, "knee": knee,
                          "thigh_len": thigh_len, "shin_len": shin_len}

    # ---------------- torso / clothing ----------------
    tw, th = s["torso_w"], s["torso_h"]
    S = s["shoulder_y"] - s["hip_y"]          # shoulder height in torso space
    ty = S - th * 0.5 + 0.02                   # torso centre in torso space
    with layer(0.12):
        # hips / lower body
        rrect(f"{who}_hips_shape", 0, -0.10, tw * 0.94, 0.30, 0.07,
              bottom, parent=torso)
        if who == "noor":
            # nightdress: flared skirt with a scalloped hem
            pts = [(-tw * 0.48, S * 0.98)]
            for i in range(9):
                x = -tw * 0.72 + i * tw * 0.18
                pts.append((x, -0.68 + (0.03 if i % 2 else -0.01)))
            pts += [(tw * 0.48, S * 0.98)]
            poly(f"{who}_dress", pts, top, parent=torso, grad=top_dark,
                 grad_axis="Y")
            for i in range(-2, 3):
                ellipse(f"{who}_dress_ruffle_{i}", i * tw * 0.22, -0.70, 0.055,
                        0.035, accent, parent=torso, alpha=0.9, seg=18)
            rrect(f"{who}_dress_stripe", 0, -0.35, tw * 0.98, 0.035, 0.01,
                  _mix(top, accent, 0.5), parent=torso, alpha=0.9)
            # peter-pan collar
            for side in (-1, 1):
                ellipse(f"{who}_dress_collar_{side}", side * 0.07, S * 0.88,
                        0.075, 0.045, accent, parent=torso, alpha=0.95, seg=18)
        elif who == "lily":
            pts = [(-tw * 0.48, S * 0.98)]
            for i in range(7):
                x = -tw * 0.74 + i * tw * 0.2467
                pts.append((x, -0.86 + (0.02 if i % 2 else -0.02)))
            pts += [(tw * 0.48, S * 0.98)]
            poly(f"{who}_nightgown", pts, top, parent=torso, grad=top_dark,
                 grad_axis="Y")
            for i in range(-2, 3):
                _stroke(f"{who}_gown_fold_{i}",
                        [(i * tw * 0.16, S * 0.80), (i * tw * 0.20, -0.62)],
                        0.009, top_dark, parent=torso, alpha=0.7)
            # smocked neckline
            rrect(f"{who}_gown_yoke", 0, S * 0.86, tw * 0.82, 0.05, 0.02,
                  accent, parent=torso, alpha=0.75)
        elif who == "sami":
            rrect(f"{who}_hoodie", 0, ty, tw, th * 1.05, 0.10,
                  top, parent=torso, grad=top_dark, grad_axis="Y")
            # hood bunched at the neck
            rrect(f"{who}_hood", 0, S * 0.94, tw * 0.88, 0.17, 0.075, top_dark,
                  parent=torso)
            for side in (-1, 1):
                _stroke(f"{who}_string_{side}",
                        [(side * 0.055, S * 0.86), (side * 0.07, S * 0.54)],
                        0.012, accent, parent=torso)
            rrect(f"{who}_pocket", 0, -0.16, tw * 0.52, 0.17, 0.05, top_dark,
                  parent=torso, alpha=0.85)
            _stroke(f"{who}_hoodie_hem", [(-tw * 0.46, -0.02),
                                           (tw * 0.46, -0.02)], 0.018,
                    top_dark, parent=torso, alpha=0.9)
        else:  # mira
            # open cardigan over a dark top
            rrect(f"{who}_inner", 0, ty, tw * 0.62, th * 1.0,
                  0.05, bottom, parent=torso, grad=top_dark, grad_axis="Y")
            for side in (-1, 1):
                pts = [(side * tw * 0.08, S * 0.99),
                       (side * tw * 0.50, S * 0.97),
                       (side * tw * 0.56, S * 0.62),
                       (side * tw * 0.54, -0.42),
                       (side * tw * 0.20, -0.40),
                       (side * tw * 0.12, S * 0.60)]
                poly(f"{who}_cardigan_{side}", pts, top, parent=torso,
                     grad=top_dark, grad_axis="Y")
                _stroke(f"{who}_cardigan_edge_{side}",
                        [(side * tw * 0.08, S * 0.97),
                         (side * tw * 0.12, S * 0.60),
                         (side * tw * 0.20, -0.38)], 0.010, ink,
                        parent=torso, alpha=0.55)
            # collar
            poly(f"{who}_collar", [(-0.11, S * 0.97), (0, S * 0.80),
                                    (0.11, S * 0.97), (0, S * 1.02)],
                 accent, parent=torso, alpha=0.95)
            for i in range(3):
                circle(f"{who}_button_{i}", tw * 0.085, S * 0.62 - i * 0.19,
                       0.018, accent, parent=torso, seg=14)
        # shoulders
        for side in (-1, 1):
            circle(f"{who}_shoulder_{side}", side * tw * 0.40, S * 0.93, 0.105,
                   top, parent=torso, seg=24)

        # neck (behind the head, bridging shoulder line and jaw)
        rrect(f"{who}_neck", 0, S + 0.02, 0.12, S + 0.20 - (S - 0.06), 0.03,
              skin_shade, parent=torso)
        poly(f"{who}_neck_light", [(-0.05, S * 0.92), (0.015, S * 0.92),
                                    (0.015, S * 1.12), (-0.05, S * 1.12)],
             skin, parent=torso, alpha=0.7)

        # torso outline
        _stroke(f"{who}_torso_outline", [
            (-tw * 0.44, S * 0.92), (-tw * 0.50, S * 0.55),
            (-tw * 0.46, -0.40)], 0.009, ink, parent=torso, alpha=0.5)
        _stroke(f"{who}_torso_outline_r", [
            (tw * 0.44, S * 0.92), (tw * 0.50, S * 0.55),
            (tw * 0.46, -0.40)], 0.009, ink, parent=torso, alpha=0.5)

    # ---------------- arms ----------------
    c["arms"] = {}
    for side, tag in ((-1, "l"), (1, "r")):
        sh = empty(f"{who}_arm_{tag}", side * s["shoulder_x"],
                   s["shoulder_y"] - s["hip_y"], 0, parent=torso)
        upper = s["arm_len"] * 0.52
        fore = s["arm_len"] * 0.48
        sleeve = top if who in ("sami", "mira") else top
        with layer(0.16):
            _tapered(f"{who}_upperarm_{tag}", 0, 0.02, 0, -upper, s["arm_w"],
                     s["arm_w"] * 0.86, sleeve, parent=sh)
            _stroke(f"{who}_arm_out_{tag}", [(side * s["arm_w"], 0.02),
                                              (side * s["arm_w"] * 0.9, -upper)],
                    0.008, ink, parent=sh, alpha=0.5)
        elbow = empty(f"{who}_fore_{tag}", 0, -upper, 0, parent=sh)
        with layer(0.15):
            bare = who in ("noor", "lily") or (who == "mira")
            _tapered(f"{who}_forearm_{tag}", 0, 0, 0, -fore, s["arm_w"] * 0.80,
                     s["arm_w"] * 0.55, skin if bare else sleeve, parent=elbow)
            # hand
            ellipse(f"{who}_hand_{tag}", 0, -fore - 0.035, 0.055, 0.070, skin,
                    parent=elbow, seg=22)
            _stroke(f"{who}_hand_line_{tag}", [(-0.025, -fore - 0.03),
                                               (0.02, -fore - 0.05)], 0.007,
                    skin_shade, parent=elbow, alpha=0.8)
        c["arms"][tag] = {"shoulder": sh, "elbow": elbow, "upper": upper,
                          "fore": fore}

    head = _head(c, s, skin, skin_shade, hair, hair_dark, eye_col, lips, ink)

    # ---------------- contact shadow ----------------
    shadow = empty(f"{who}_shadow", x, y, zbase + 0.0015)
    w = cdef["height_m"] * 0.34
    h = cdef["height_m"] * 0.135
    for i, (k, a) in enumerate([(1.5, 0.09), (1.2, 0.13), (0.9, 0.18), (0.6, 0.22)]):
        el = ellipse(f"{who}_shadow_{i}", 0, 0, w * k, h * k, "#000000",
                     alpha=a, parent=shadow, seg=40)
        el.rotation_euler[0] = math.radians(90)
    c["shadow"] = shadow
    c["shadow_w"] = w

    # ---------------- state ----------------
    c.update({"t": 0.0, "blink_phase": 0.0, "mouth_variant": "closed",
              "eye_dir": (0.0, 0.0), "level": level})
    c["default_pose"] = {"head_tilt": 0.0, "lean": 0.0, "bob": 0.0,
                         "arm_l": 4.0, "arm_r": 4.0, "elbow_l": 6.0,
                         "elbow_r": 6.0, "leg_l": 0.0, "leg_r": 0.0,
                         "knee_l": 0.0, "knee_r": 0.0, "hip_drop": 0.0,
                         "hip_shift": 0.0}
    return c


# ---------------------------------------------------------------------------
# posing
# ---------------------------------------------------------------------------
def _lerp(a, b, t):
    return a + (b - a) * t


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _sway(t, period=4.6):
    return math.sin(2 * math.pi * t / period)


def apply_pose(c, t: float, clip: str = "idle", amp: float = 1.0,
               mouth: float = 0.0, mouth_variant: str | None = None,
               look=(0.0, 0.0), brow: float = 0.0, head_turn: float = 0.0,
               blink: bool = True, expr: str = "fear"):
    """Pose every bone for time ``t`` (seconds) inside the shot.

    Returns the pose dict (also useful for QC: feet stay at y=0 unless the
    clip is a lift/climb).
    """
    s = c["spec"]
    p = dict(c["default_pose"])
    ph = t * 2.0 * math.pi
    breathe = _sway(t, 3.6) * 0.012
    idle_sway = _sway(t, 5.2) * 1.2

    # ---------------- clip poses ----------------
    if clip == "walk":
        step = math.sin(t * 2.0 * math.pi * 1.65)
        p["leg_l"] = step * 26.0 * amp
        p["leg_r"] = -step * 26.0 * amp
        p["knee_l"] = max(0.0, -step) * 26.0 * amp
        p["knee_r"] = max(0.0, step) * 26.0 * amp
        p["arm_l"] = 4.0 - step * 20.0 * amp
        p["arm_r"] = 4.0 + step * 20.0 * amp
        p["elbow_l"] = 8.0 + max(0.0, step) * 10.0
        p["elbow_r"] = 8.0 + max(0.0, -step) * 10.0
        p["bob"] = abs(math.cos(t * 2.0 * math.pi * 1.65)) * 0.035 * amp
        p["lean"] = 2.0 + 2.0 * math.sin(t * 2.6)
        p["hip_shift"] = step * 0.02
    elif clip == "run":
        step = math.sin(t * 2.0 * math.pi * 2.4)
        p["leg_l"] = step * 46.0
        p["leg_r"] = -step * 46.0
        p["knee_l"] = max(0.0, -step) * 52.0
        p["knee_r"] = max(0.0, step) * 52.0
        p["arm_l"] = -18.0 - step * 34.0
        p["arm_r"] = -18.0 + step * 34.0
        p["elbow_l"] = 34.0
        p["elbow_r"] = 34.0
        p["bob"] = abs(math.cos(t * 2.0 * math.pi * 2.4)) * 0.07
        p["lean"] = 9.0
        p["head_tilt"] = -6.0
    elif clip == "climb":
        step = math.sin(t * 2.0 * math.pi * 1.3)
        p["leg_l"] = 20.0 + step * 22.0
        p["leg_r"] = 20.0 - step * 22.0
        p["knee_l"] = 38.0 + max(0.0, step) * 24.0
        p["knee_r"] = 38.0 + max(0.0, -step) * 24.0
        p["arm_l"] = -34.0 + step * 16.0
        p["arm_r"] = -34.0 - step * 16.0
        p["elbow_l"] = 24.0
        p["elbow_r"] = 24.0
        p["bob"] = step * 0.03
        p["lean"] = 6.0
    elif clip in ("sit", "sleep", "wake"):
        p["hip_drop"] = 0.30
        # The cut-out rig can only swing limbs inside the picture plane, so a
        # forward thigh reads as a sideways splay. Keep the thighs almost
        # vertical and fold the shins back under the dress: a compact sitting
        # silhouette with no splits.
        p["leg_l"] = 12.0
        p["leg_r"] = 10.0
        p["knee_l"] = -100.0
        p["knee_r"] = -96.0
        p["arm_l"] = 7.0
        p["arm_r"] = 7.0
        p["elbow_l"] = 24.0
        p["elbow_r"] = 24.0
        if clip == "wake":
            p["lean"] = -3.0
            p["arm_l"] = 10.0 + 4.0 * _sway(t, 2.0)
    elif clip == "kneel":
        p["hip_drop"] = 0.55
        p["leg_l"] = 76.0
        p["leg_r"] = 10.0
        p["knee_l"] = -88.0
        p["knee_r"] = -18.0
        p["arm_l"] = 30.0
        p["arm_r"] = 30.0
        p["elbow_l"] = 40.0
        p["elbow_r"] = 40.0
        p["lean"] = 16.0
    elif clip == "cower" or clip == "hide":
        p["hip_drop"] = 0.42
        p["leg_l"] = 58.0
        p["leg_r"] = 54.0
        p["knee_l"] = -62.0
        p["knee_r"] = -58.0
        p["arm_l"] = 34.0
        p["arm_r"] = 30.0
        p["elbow_l"] = 22.0
        p["elbow_r"] = 19.0
        p["lean"] = 18.0
        p["head_tilt"] = -14.0
    elif clip == "reach":
        p["arm_r"] = -64.0
        p["elbow_r"] = 8.0
        p["arm_l"] = 8.0
        p["lean"] = 4.0
        p["head_tilt"] = 4.0
    elif clip == "grab":
        p["arm_r"] = -52.0
        p["elbow_r"] = 42.0
        p["arm_l"] = -48.0
        p["elbow_l"] = 38.0
        p["lean"] = 6.0
    elif clip == "open":
        p["arm_r"] = -72.0
        p["elbow_r"] = 12.0
        p["arm_l"] = 6.0
        p["lean"] = 5.0
    elif clip == "point":
        p["arm_r"] = -76.0
        p["elbow_r"] = -4.0
        p["lean"] = 3.0
    elif clip == "look":
        p["arm_l"] = 8.0
        p["arm_r"] = 8.0
        p["elbow_l"] = 12.0
        p["elbow_r"] = 12.0
        p["hip_shift"] = 0.015
    elif clip == "freeze":
        p["arm_l"] = 16.0
        p["arm_r"] = 16.0
        p["elbow_l"] = 20.0
        p["elbow_r"] = 20.0
        p["lean"] = 0.0
        p["leg_l"] = 2.0
        p["leg_r"] = -2.0
    elif clip == "cry":
        p["arm_l"] = 58.0
        p["arm_r"] = 58.0
        p["elbow_l"] = 96.0
        p["elbow_r"] = 96.0
        p["lean"] = 13.0
        p["head_tilt"] = 10.0
        p["hip_drop"] = 0.10
    elif clip == "count":
        p["arm_r"] = -34.0
        p["elbow_r"] = 62.0
        p["arm_l"] = 20.0
        p["elbow_l"] = 52.0
        p["lean"] = 6.0
    elif clip == "wave":
        p["arm_r"] = -108.0
        p["elbow_r"] = 18.0 + math.sin(t * 6.0) * 14.0
        p["head_tilt"] = 4.0
    elif clip == "peek":
        p["lean"] = 8.0
        p["head_tilt"] = 6.0
        p["arm_l"] = 30.0
        p["elbow_l"] = 40.0
    elif clip == "stand":
        pass
    # idle / breath / weight shift
    if clip not in ("sit", "kneel", "cower", "hide", "sleep"):
        p["hip_shift"] += idle_sway * 0.006
        p["bob"] += breathe * 0.6

    p["lean"] += _sway(t, 2.7) * 0.5 * amp
    p["head_tilt"] += head_turn * 0.35 + _sway(t, 3.1) * 0.8
    p["bob"] += _sway(t, 3.6) * 0.004

    # ---------------- expression overlays ----------------
    if expr in ("fear", "terror"):
        p["head_tilt"] = p["head_tilt"] * 0.6 - 2.0
        p["lean"] = p["lean"] - 2.0
        p["arm_l"] = max(p["arm_l"], 12.0)
        p["arm_r"] = max(p["arm_r"], 12.0)
    elif expr == "grief":
        p["head_tilt"] += 7.0
        p["lean"] += 4.0
    elif expr == "menace":
        p["head_tilt"] -= 5.0
        p["lean"] -= 3.0

    # ---------------- apply transforms ----------------
    c["hips"].location[1] = s["hip_y"] + p["bob"] - p["hip_drop"]
    c["hips"].location[0] = p["hip_shift"]
    c["torso"].rotation_euler[2] = math.radians(-p["lean"] * 0.45)
    c["head"].rotation_euler[2] = math.radians(p["head_tilt"])
    c["arms"]["l"]["shoulder"].rotation_euler[2] = math.radians(p["arm_l"])
    c["arms"]["r"]["shoulder"].rotation_euler[2] = math.radians(-p["arm_r"])
    c["arms"]["l"]["elbow"].rotation_euler[2] = math.radians(p["elbow_l"])
    c["arms"]["r"]["elbow"].rotation_euler[2] = math.radians(-p["elbow_r"])
    c["legs"]["l"]["thigh"].rotation_euler[2] = math.radians(p["leg_l"])
    c["legs"]["r"]["thigh"].rotation_euler[2] = math.radians(-p["leg_r"])
    c["legs"]["l"]["knee"].rotation_euler[2] = math.radians(-p["knee_l"])
    c["legs"]["r"]["knee"].rotation_euler[2] = math.radians(p["knee_r"])

    # ---------------- face ----------------
    update_expression(c, t, mouth=mouth, mouth_variant=mouth_variant,
                      look=look, brow=brow, blink=blink, expr=expr)
    c["t"] = t
    return p


def update_expression(c, t: float, mouth: float = 0.0,
                      mouth_variant: str | None = None, look=(0.0, 0.0),
                      brow: float = 0.0, blink: bool = True, expr: str = "fear"):
    # eyes: blink every ~3.4 s with a 0.12 s close
    closed = False
    if blink:
        phase = (t + c["blink_phase"]) % 3.7
        closed = 0.06 < phase < 0.17
    for tag, e in c["eyes"].items():
        for k in ("white", "iris", "pupil", "hi", "lash", "lash2"):
            e[k].hide_render = closed
            e[k].hide_viewport = closed
        e["closed"].hide_render = not closed
        e["closed"].hide_viewport = not closed
        # iris dart
        dx = look[0] * e["rx"] * 0.34
        dy = look[1] * e["ry"] * 0.30
        for k in ("iris", "pupil", "hi"):
            e[k].location[0] = e["cx"] + dx
            e[k].location[1] = e["cy"] + dy

    # brows: fear lifts the inner ends, anger drops them
    for tag, b in c["brows"].items():
        side = -1 if tag == "l" else 1
        base = -2.0 if expr in ("fear", "terror") else 2.0
        b.rotation_euler[2] = math.radians(base + brow * 8.0 * side * -1)
        b.location[1] = c["spec"]["brow_y"] + (0.012 if expr in ("fear", "terror") else 0.0)

    # mouth: explicit variant wins, else amplitude mapping
    kind = mouth_variant
    if kind is None:
        if mouth < 0.06:
            kind = "closed"
        elif mouth < 0.30:
            kind = "small"
        elif mouth < 0.68:
            kind = "wide"
        else:
            kind = "scream"
    visible = {kind}
    if kind in ("wide", "scream", "grit"):
        visible.add(kind + "_extra")
    for name, obj in c["mouths"].items():
        objs = obj if isinstance(obj, list) else [obj]
        hide = name not in visible
        for o in objs:
            o.hide_render = hide
            o.hide_viewport = hide
    # jaw scale for speech emphasis
    if kind in ("small", "wide", "scream"):
        group = c["mouths"].get(kind)
        if group is not None:
            for o in (group if isinstance(group, list) else [group]):
                if hasattr(o, "scale"):
                    o.scale[1] = 0.75 + 0.75 * max(0.0, min(1.0, mouth))
    c["mouth_variant"] = kind


def set_level(c, level: str):
    """Re-tint a character for a new light level (used by export_blend only)."""
    c["level"] = level


# ---------------------------------------------------------------------------
# QC helpers
# ---------------------------------------------------------------------------
def foot_world_z(c) -> float:
    """Feet are the root origin; this must equal the floor Z (0.0)."""
    return float(c["root"].location[2])


def height_m(c) -> float:
    return float(c["height"])
