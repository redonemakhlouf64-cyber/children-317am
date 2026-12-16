"""Shot assembly: 3D set + 2D cast + camera move + effects, per episode shot.

``build(ep_num, shot, scene)`` returns ``(scene, update_fn, meta)`` where
``update_fn(local_frame)`` positions every animated element for that frame.
The same code path is used for previews, final renders and .blend export, so
what you see in a still is what lands in the episode.
"""
from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path

import bpy
from mathutils import Vector

import characters
import cinema
import config
import fx
import sets


MOOD_BY_ENV = {
    "ext_house": "night", "garden": "dark", "foyer": "night",
    "hallway": "night", "stairs": "night", "bedroom_noor": "night",
    "bedroom_sami": "night", "kitchen": "night", "attic": "dark",
    "basement": "sick", "void_hall": "void", "living": "amber",
}

LEVEL_BY_MOOD = {
    "night": "night", "dark": "dark", "sick": "sick", "void": "dark",
    "amber": "amber", "dawn": "dawn",
}

EXPOSURE = {"night": 1.05, "dark": 1.15, "sick": 0.95, "void": 1.05,
            "amber": 0.75, "dawn": 0.25}

GRADE_LOOK = {
    "dread": ("AgX", "AgX - Medium High Contrast"),
    "cold": ("AgX", "AgX - High Contrast"),
    "sick": ("AgX", "AgX - Base Contrast"),
    "amber": ("AgX", "AgX - Medium High Contrast"),
    "void": ("AgX", "AgX - Very High Contrast"),
    "dawn": ("AgX", "AgX - Medium Contrast"),
}


# ---------------------------------------------------------------------------
# lip-sync track
# ---------------------------------------------------------------------------
class Lipsync:
    """Mouth amplitude + viseme for a speaker at a given episode time."""

    def __init__(self, ep_num: int):
        self.lines = []
        path = config.ROOT / "narration" / "lipsync.json"
        if path.exists():
            try:
                data = json.loads(path.read_text())
                self.lines = data.get("episodes", {}).get(str(ep_num), [])
            except Exception:
                self.lines = []
        self._cache = {}

    def sample(self, speaker, t_abs):
        for ln in self.lines:
            if ln.get("speaker") != speaker:
                continue
            if ln["start"] <= t_abs <= ln["end"]:
                env = ln.get("env") or []
                if not env:
                    return 0.0, None
                fps = ln.get("fps", config.FPS)
                i = int((t_abs - ln["start"]) * fps)
                i = max(0, min(len(env) - 1, i))
                a = env[i]
                # light smoothing against 30 fps steps
                a2 = env[max(0, i - 1)]
                a3 = env[min(len(env) - 1, i + 1)]
                a = (a2 + a * 2 + a3) / 4.0
                return a, None
        return 0.0, None


def _synth_mouth(speaker, t_abs, text, start, end):
    """Fallback when narration has not been generated yet."""
    if not (start <= t_abs <= end):
        return 0.0
    rng = random.Random(int(t_abs * 30) * 31 + len(text) + sum(map(ord, speaker)))
    base = 0.25 + 0.55 * abs(math.sin(t_abs * 9.3)) * rng.uniform(0.4, 1.0)
    return min(1.0, base)


# ---------------------------------------------------------------------------
# cast layout
# ---------------------------------------------------------------------------
def _layout(cdefs, env, shot):
    """Spread cast members who share a mark and resolve their world points."""
    grouped = {}
    for c in cdefs:
        grouped.setdefault(c["at"], []).append(c)
    out = []
    for mark, members in grouped.items():
        entry = env["marks"].get(mark, (0.0, 0.0, 0.0))
        mx, my = entry[0], entry[1]
        mz = entry[2] if len(entry) > 2 else 0.0
        n = len(members)
        for i, c in enumerate(members):
            if n == 1:
                dx = 0.0
            else:
                dx = (i - (n - 1) / 2.0) * 0.62
            # keep children slightly closer to camera than adults on the same mark
            dy = -0.20 * i if n > 1 else 0.0
            out.append({**c, "pos": (mx + dx + c.get("dx", 0.0), my + dy),
                        "z": mz})
    return out


def _path(c, shot):
    """Per-frame world position for a cast member (walk/run/climb drift)."""
    x, y = c["pos"]
    action = c["action"]
    o = shot.get("cam_opts") or {}
    move = o.get("move")
    if move and c.get("lead", True):
        dx, dy = move
    elif action == "walk":
        dx, dy = 0.0, 0.42
    elif action == "run":
        dx, dy = 0.0, -0.55
    elif action == "climb":
        dx, dy = 0.0, 0.38
    else:
        return lambda u: (x, y)
    return lambda u: (x + dx * u, y + dy * u)


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def build(ep_num, shot, scene):
    cfg_ep = config.EPISODE_BY_NUM[ep_num]
    env_key = shot["env"]
    mood = shot.get("mood") or MOOD_BY_ENV.get(env_key, "night")
    if env_key == "ext_house" and cfg_ep["grade"] == "dawn" and \
            shot["id"] in ("s08", "s09", "s10", "s11", "s12"):
        mood = "dawn"
    level = LEVEL_BY_MOOD.get(mood, "night")

    sets.reset()
    env = sets.build(env_key, scene, mood)
    env["mood"] = mood

    # ---- cast ----
    cast_specs = _layout(shot.get("cast", []), env, shot)
    cast = []
    for i, cs in enumerate(cast_specs):
        ch = characters.build(cs["who"], cs["pos"][0], cs["pos"][1], scene,
                              level=level, facing=cs.get("facing", 0.0),
                              zbase=cs.get("z", 0.0))
        ch["blink_phase"] = (i * 1.37 + ep_num * 0.41) % 3.7
        ch["action"] = cs["action"]
        ch["who_key"] = cs["who"]
        ch["path"] = _path(cs, shot)
        cast.append(ch)

    cast_info = [{"who": c["who"], "pos": (c["root"].location.x,
                                           c["root"].location.y),
                  "height": c["height"]} for c in cast]

    # ---- camera rig ----
    rig = cinema.setup(scene, env, shot, cast_info, cast)

    # Characters are billboarded horizontally in update() (yaw around the
    # vertical axis).  A Track-To constraint would tilt the standee back
    # toward an elevated lens, shortening the figure and dropping the head
    # out of medium/close framing.

    # ---- effects ----
    st = fx.build(scene, shot, env)

    # ---- lip sync ----
    lip = Lipsync(ep_num)
    speaker_at = {}
    for ln in shot.get("lines", []):
        speaker_at.setdefault(ln["speaker"], []).append(ln)

    # ---- render / grade ----
    scene.render.fps = config.FPS
    scene.render.fps_base = 1.0
    scene.frame_start = 0
    scene.frame_end = max(1, shot["frames"] - 1)
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = GRADE_LOOK.get(cfg_ep["grade"],
                                                  ("AgX", "None"))[1]
    except Exception:
        pass
    scene.view_settings.exposure = float(shot.get("cam_opts", {}).get(
        "exposure", EXPOSURE.get(mood, 0.3)))
    scene.render.film_transparent = False
    scene.render.use_motion_blur = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 20

    # ---- per-frame state ----
    FPS = config.FPS
    dur = shot["frames"] / FPS
    moves = {c["who"]: c["path"] for c in cast}

    meta = {
        "episode": ep_num, "shot": shot["id"], "env": env_key, "mood": mood,
        "cast": [{"who": c["who"], "height": c["height"],
                  "feet_z": characters.foot_world_z(c),
                  "surface_z": round(float(c.get("zbase", 0.0)), 4)}
                 for c in cast],
        "fx": st.info, "camera": shot["cam"], "target": shot["target"],
        "bounds": env.get("bounds"),
        "camera_samples": [], "feet_samples": [],
    }

    def update(local_frame: int):
        t = local_frame / FPS
        u = local_frame / max(1, shot["frames"] - 1)
        abs_t = shot["start_s"] + t
        positions = {}
        for c in cast:
            px, py = c["path"](u)
            c["root"].location.x = px
            c["root"].location.y = py
            c["shadow"].location.x = px
            c["shadow"].location.y = py
            positions[c["who"]] = Vector((px, py, 0.0))
            # mouth from dialogue
            amp, variant = 0.0, None
            for ln in speaker_at.get(c["who_key"], []):
                if ln["start"] - 0.03 <= t <= ln["end"] + 0.03:
                    amp, variant = lip.sample(c["who_key"], abs_t)
                    if amp == 0.0 and not lip.lines:
                        amp = _synth_mouth(c["who_key"], t, ln["text"],
                                           ln["start"], ln["end"])
                    break
            # look direction: toward the camera by default, or at a co-star
            look = (math.sin(t * 0.7 + c["blink_phase"]) * 0.35, 0.05)
            other = None
            for o in cast:
                if o is not c:
                    other = o
                    break
            if other is not None and c["action"] in ("look", "idle", "sit", "freeze"):
                dx = other["root"].location.x - c["root"].location.x
                look = (max(-1, min(1, dx * 0.8)), 0.0)
            expr = "fear" if c["action"] in ("cower", "hide", "run", "freeze") else "neutral"
            if c["action"] == "cry":
                expr = "grief"
            if c["who_key"] == "lily":
                expr = "menace" if c["action"] in ("idle", "sit", "wave") else expr
            head_turn = 0.0
            if c["action"] in ("look", "freeze"):
                head_turn = math.sin(t * 0.55 + c["blink_phase"]) * 4.0
            characters.apply_pose(
                c, t, clip=c["action"], amp=1.0,
                mouth=amp, mouth_variant=variant,
                look=look, head_turn=head_turn,
                blink=c["who_key"] != "lily",
                expr=expr,
            )
        rig.update(local_frame, positions)
        # horizontal billboard: local +Z faces the camera in plan view while
        # local +Y stays world up, so feet and height remain exact.
        cam_loc = rig._cam.location
        for c in cast:
            r = c["root"]
            az = math.atan2(cam_loc.y - r.location.y, cam_loc.x - r.location.x)
            r.rotation_euler = (math.radians(90.0), 0.0,
                                az + math.radians(90.0))
        st.update(t)
        if local_frame % 10 == 0:
            cam = rig._cam
            meta["camera_samples"].append(
                [round(cam.location.x, 3), round(cam.location.y, 3),
                 round(cam.location.z, 3)])
            meta["feet_samples"].append(
                [round(characters.foot_world_z(c), 4) for c in cast])
        meta["frame_count"] = shot["frames"]

    return scene, update, meta
