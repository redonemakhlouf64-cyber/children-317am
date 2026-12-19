"""Single source of truth for "The Children at 3:17 AM".

Eight connected 60-second horror episodes, vertical 1080x1920 @ 30 fps,
hybrid production: illustrated 2D characters placed inside lit, textured 3D
sets.  This module is pure Python (no bpy) so tests, narration, audio,
captions and the finalizer can import it anywhere.

Episode structure
-----------------
Every episode is exactly 1800 frames (60.000 s).  Shots are contiguous and
fully cover 0..1800.  Dialogue lines live inside a shot and are addressed by
(speaker, text, start_offset, end_offset) so authoring stays readable and the
validator can guarantee that no two voices collide.

Camera direction is data: each shot names a preset from ``cinema`` and the
environment mark it is aimed at.  Nothing is random.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FPS = 30
WIDTH = 1080
HEIGHT = 1920
EPISODE_SECONDS = 60.0
EPISODE_FRAMES = 1800
SERIES_TITLE = "THE CHILDREN AT 3:17 AM"
SERIES_SLUG = "children_317am"

# ---------------------------------------------------------------------------
# Cast.  Designs are fixed here and reused by every episode (same palette,
# same proportions, same hair) - the requirement is identical designs across
# all eight episodes.
# ---------------------------------------------------------------------------
CAST = {
    "mira": {
        "name": "Mira", "kind": "adult", "height_m": 1.68,
        "skin": "#E9B98F", "skin_shade": "#D19A6E", "hair": "#2A1C1A",
        "hair_style": "bun", "top": "#7C5A46", "top_dark": "#5E4232",
        "bottom": "#3B3A46", "shoes": "#33292A", "accent": "#C9A227",
        "eye": "#3B2A20", "lips": "#B26A63",
    },
    "noor": {
        "name": "Noor", "kind": "child", "height_m": 1.18,
        "skin": "#D9A077", "skin_shade": "#BD835B", "hair": "#241615",
        "hair_style": "curls", "top": "#B3453F", "top_dark": "#8E332F",
        "bottom": "#B3453F", "shoes": "#4A3A3A", "accent": "#F2D7C0",
        "eye": "#2A1B16", "lips": "#A9605A",
    },
    "sami": {
        "name": "Sami", "kind": "child", "height_m": 1.38,
        "skin": "#E2AE83", "skin_shade": "#C48F66", "hair": "#1E1512",
        "hair_style": "short", "top": "#3E5B8C", "top_dark": "#2D456D",
        "bottom": "#2F3542", "shoes": "#3A3F4A", "accent": "#C8D3E6",
        "eye": "#241A16", "lips": "#A05C55",
    },
    "lily": {
        "name": "Lily", "kind": "child", "height_m": 1.24,
        "skin": "#E7D8CF", "skin_shade": "#C9B6AB", "hair": "#141114",
        "hair_style": "wet_long", "top": "#D9D6D0", "top_dark": "#B7B2AB",
        "bottom": "#D9D6D0", "shoes": "#8E8A85", "accent": "#8FA6A0",
        "eye": "#0E0D10", "lips": "#9C7D7B",
    },
}

# Dialogue casting.  edge-tts voice + pitch offset; rate is fitted per line.
VOICES = {
    "narrator": {"voice": "en-GB-OliverNeural", "pitch": "-6Hz", "rate": "+0%", "role": "Narration"},
    "mira":     {"voice": "en-GB-HollieNeural", "pitch": "+0Hz", "rate": "+0%", "role": "Mira"},
    "noor":     {"voice": "en-US-AnaNeural",   "pitch": "+6Hz", "rate": "+0%", "role": "Noor"},
    "sami":     {"voice": "en-US-AndrewNeural", "pitch": "+46Hz", "rate": "+6%", "role": "Sami"},
    "lily":     {"voice": "en-US-AvaNeural",   "pitch": "-14Hz", "rate": "-12%", "role": "Lily"},
}

# ---------------------------------------------------------------------------
# Environments (3D) and their standing marks (x, y in metres, floor z = 0).
# Marks are shared vocabulary between sets.py, cinema.py and shots.py.
# ---------------------------------------------------------------------------
ENV_MARKS = {
    "ext_house": {
        "porch": (0.0, 2.2), "door": (0.0, 3.0), "lawn": (0.0, -3.4),
        "window_up": (2.1, 0.2), "path": (-2.2, -1.4), "street": (0.0, -9.0),
    },
    "foyer": {
        "center": (0.0, 0.0), "door": (0.0, 2.7), "stairfoot": (-2.1, 1.3),
        "window": (2.3, 1.2), "window_face": (2.25, 3.62),
        "hallmouth": (-3.0, 0.2), "westwall": (2.6, 0.0),
    },
    "hallway": {
        "center": (0.0, 0.0), "far": (0.0, 6.4), "stairs": (1.7, 4.3),
        "end": (0.0, 8.2), "mirror": (1.4, 2.1), "door_left": (-2.2, 3.1),
        "clock": (0.0, 7.9),
    },
    "stairs": {"foot": (0.0, 0.0, 0.0), "mid": (0.0, 2.0, 1.4),
               "top": (0.0, 4.1, 2.6)},
    "bedroom_noor": {
        "bed": (-0.7, 1.9), "window": (1.7, 2.4), "door": (0.0, -1.9),
        "floor": (0.3, 0.2), "closet": (-2.0, 0.6),
    },
    "bedroom_sami": {
        "bed": (-0.7, 1.9), "window": (1.7, 2.4), "door": (0.0, -1.9),
        "floor": (0.3, 0.2), "desk": (1.8, 0.9),
    },
    "kitchen": {
        "table": (0.0, 0.66), "counter": (-2.0, 2.3), "backdoor": (-2.7, -1.0),
        "doorway": (2.4, -1.5), "fridge": (2.3, 2.3), "sink": (-1.9, 2.0),
    },
    "attic": {
        "center": (0.0, 1.1), "hatch": (0.0, -1.7), "chair": (-1.3, 2.0),
        "boxes": (1.5, 1.9), "eave": (-2.2, 1.0), "lamp": (0.0, 3.0),
    },
    "basement": {
        "center": (0.0, 0.0), "drain": (1.5, 2.1), "bulb": (0.0, 2.0),
        "stairs": (0.0, -3.2), "shelf": (-2.1, 1.7), "water": (1.0, 0.6),
    },
    "garden": {
        "lawn": (0.0, 2.2), "window_up": (2.0, -1.2), "tree": (-2.5, 1.3),
        "gate": (0.0, 6.5), "path": (1.2, 0.0), "hedge": (-1.6, 4.4),
    },
    "void_hall": {
        "center": (0.0, 0.0), "end": (0.0, 7.0), "door_left": (-2.1, 3.2),
        "door_right": (2.1, 3.2), "far": (0.0, 10.0),
    },
    "living": {
        "center": (0.0, 0.0), "sofa": (-1.7, 1.5), "window": (2.2, 1.9),
        "door": (0.0, -1.7), "tv": (1.9, 0.6),
    },
}

# Camera presets implemented in cinema.py.  Kept here for validation/tests.
CAMERA_PRESETS = (
    "establish", "medium", "close", "ecu", "low", "high", "ots", "track",
    "push", "pull", "crane", "handheld", "pov", "tilt", "orbit", "follow",
)

ACTIONS = (
    "idle", "sleep", "wake", "walk", "run", "look", "reach", "open", "climb",
    "cower", "sit", "stand", "point", "hide", "cry", "grab", "freeze",
    "peek", "count", "wave", "kneel", "hold",
)

FX_KEYS = ("rain", "heavy_rain", "fog", "dust", "lightning", "flicker",
           "wet", "smoke", "reflection", "embers")

GRADES = {
    "dread":    {"lift": "#0B1018", "gain": "#8FA6B8", "gamma": "#40484F", "sat": 0.92},
    "cold":     {"lift": "#0A0F1A", "gain": "#7E97B5", "gamma": "#3C444E", "sat": 0.85},
    "sick":     {"lift": "#0D1210", "gain": "#8FA88F", "gamma": "#424A40", "sat": 0.80},
    "amber":    {"lift": "#150E0A", "gain": "#C9A06A", "gamma": "#4A4038", "sat": 0.95},
    "void":     {"lift": "#05070B", "gain": "#6E7E92", "gamma": "#333A44", "sat": 0.70},
    "dawn":     {"lift": "#101014", "gain": "#D9B98F", "gamma": "#4C4840", "sat": 1.02},
}


# ---------------------------------------------------------------------------
# Shot authoring helper
# ---------------------------------------------------------------------------
def shot(sid, slug, dur, env, cam, target, cast=(), fx=(), sfx=(), lines=(),
         note="", **cam_opts):
    """One directed shot.

    cast : (who, mark, action, facing) - facing is degrees around Z relative
           to camera (0 = facing camera, 180 = back to camera)
    lines: (speaker, text, rel_start, rel_end)
    sfx  : (cue_name, rel_time) pairs, resolved by make_audio.py
    """
    return {
        "id": sid, "slug": slug, "dur": float(dur), "env": env,
        "cam": cam, "target": target,
        "cast": [{"who": c[0], "at": c[1], "action": c[2],
                  "facing": (c[3] if len(c) > 3 else 0.0)} for c in cast],
        "fx": list(fx), "sfx": [list(s) for s in sfx],
        "lines": [{"speaker": l[0], "text": l[1], "start": float(l[2]),
                   "end": float(l[3])} for l in lines],
        "note": note, "cam_opts": cam_opts,
    }


def _ep(num, title, slug, logline, grade, music, shots, tagline=""):
    start = 0.0
    out = []
    for s in shots:
        s = dict(s)
        s.update({"episode": num, "start_s": round(start, 3),
                  "end_s": round(start + s["dur"], 3),
                  "start_frame": int(round(start * FPS)),
                  "frames": int(round(s["dur"] * FPS))})
        s["end_frame"] = s["start_frame"] + s["frames"]
        for ln in s["lines"]:
            ln["abs_start"] = round(start + ln["start"], 3)
            ln["abs_end"] = round(start + ln["end"], 3)
            ln["shot_id"] = s["id"]
        start += s["dur"]
        out.append(s)
    return {
        "num": num, "title": title, "slug": slug, "logline": logline,
        "grade": grade, "music": music, "tagline": tagline, "shots": out,
        "duration_s": round(start, 3),
        "frame_count": sum(s["frames"] for s in out),
    }


# ===========================================================================
# EPISODE 1 - The Knock at 3:17 AM
# ===========================================================================
EP1 = _ep(1, "The Knock at 3:17 AM", "the-knock", 
    "A family moves into 17 Alder Lane. On the sixth night, someone knocks at 3:17 AM.",
    "dread", {"root": "D2", "tempo": 48, "motif": "music_box"},
    [
    shot("s01", "house_in_rain", 5.0, "ext_house", "establish", "porch",
         fx=("heavy_rain", "fog", "lightning"),
         sfx=[("rain_start", 0.0), ("thunder_far", 2.6)],
         lines=[("narrator", "Some houses wait for you to fall asleep.", 0.6, 4.4)],
         note="Rain-soaked establishing shot, one lit window upstairs. Slow push."),
    shot("s02", "the_knock", 4.5, "foyer", "close", "door",
         fx=("flicker", "dust"),
         sfx=[("knock_three", 0.9), ("knock_three", 3.1)],
         lines=[("narrator", "This one waits for 3:17.", 0.5, 4.0)],
         note="Extreme close-up on the front door as three knocks land."),
    shot("s03", "noor_wakes", 5.0, "bedroom_noor", "medium", "bed",
         cast=[("noor", "bed", "wake")], fx=("rain",),
         sfx=[("rain_soft", 0.0), ("knock_three", 2.8)],
         lines=[("noor", "Mum... someone's at the door.", 1.5, 4.4)],
         note="Noor sits up; rain crawls down the window behind her."),
    shot("s04", "corridor_walk", 6.0, "hallway", "track", "center",
         cast=[("mira", "center", "walk")], fx=("flicker", "dust"),
         sfx=[("footsteps_slow", 0.4), ("house_creak", 3.2)],
         lines=[("narrator", "We had been in the house six days.", 0.5, 3.2),
                ("mira", "Sami? Noor? Stay in your rooms.", 3.6, 5.8)],
         note="Lateral track with Mira; hallway lights stutter."),
    shot("s05", "empty_door", 7.0, "foyer", "ots", "door",
         cast=[("mira", "center", "open")], fx=("heavy_rain", "fog", "lightning"),
         sfx=[("door_open", 2.3), ("rain_loud", 2.5), ("thunder_near", 5.6)],
         lines=[("mira", "Hello?", 2.9, 4.2), ("narrator", "There was no one there.", 4.8, 6.6)],
         note="Over Mira's shoulder: the door swings onto empty rain."),
    shot("s06", "wet_footsteps", 5.5, "ext_house", "low", "porch",
         fx=("heavy_rain", "wet"), sfx=[("rain_loud", 0.0)],
         lines=[("narrator", "Only wet footprints, small ones, walking in.", 0.6, 5.0)],
         note="Low angle on the step: child-sized prints cross the threshold."),
    shot("s07", "prints_stop", 7.0, "foyer", "high", "center",
         cast=[("mira", "center", "look")], fx=("dust",),
         sfx=[("heartbeat", 0.5), ("house_creak", 4.0)],
         lines=[("mira", "They stop in the middle of the room.", 1.0, 4.4),
                ("narrator", "There were no prints going out.", 5.0, 6.7)],
         note="High angle: wet prints end at Mira's feet."),
    shot("s08", "sami_on_stairs", 6.0, "stairs", "low", "top",
         cast=[("sami", "top", "look"), ("mira", "foot", "look")], fx=("flicker",),
         sfx=[("footstep_wood", 1.0)],
         lines=[("sami", "Mum? Who was it?", 0.8, 2.6),
                ("mira", "No one, Sami. Go back to bed.", 3.2, 5.6)],
         note="Low angle up the staircase; Sami framed by the landing light."),
    shot("s09", "clock_317", 5.5, "hallway", "ecu", "mirror",
         fx=("flicker", "dust"), sfx=[("clock_tick", 0.2), ("clock_stop", 3.4)],
         lines=[("narrator", "At 3:17 exactly, the knocking stopped.", 0.6, 4.8)],
         note="Extreme close-up of the hallway clock; the second hand dies."),
    shot("s10", "window_figure", 4.5, "ext_house", "pull", "window_up",
         fx=("heavy_rain", "lightning", "fog"),
         sfx=[("thunder_near", 1.4), ("sting_low", 2.8)],
         lines=[("narrator", "But something was still awake.", 1.0, 4.0)],
         note="Pull back from the upstairs window - a small silhouette."),
    shot("s11", "her_face", 4.0, "ext_house", "ecu", "window_up",
         fx=("heavy_rain", "lightning"),
         sfx=[("whisper_soft", 1.2), ("sting_high", 3.0)],
         lines=[("lily", "You opened it.", 1.4, 3.2)],
         note="Extreme close-up: Lily's face at the glass. Hard cut to black."),
    ],
    tagline="Episode 1 of 8")

# ===========================================================================
# EPISODE 2 - Someone Is Upstairs
# ===========================================================================
EP2 = _ep(2, "Someone Is Upstairs", "someone-upstairs",
    "The attic was sealed for forty years. Tonight, footsteps walk above the children's rooms.",
    "cold", {"root": "D2", "tempo": 52, "motif": "footsteps"},
    [
    shot("s01", "ceiling_steps", 5.0, "bedroom_sami", "medium", "bed",
         cast=[("sami", "bed", "wake")], fx=("dust",),
         sfx=[("footstep_above", 0.5), ("footstep_above", 1.9), ("footstep_above", 3.4)],
         lines=[("narrator", "The attic had been sealed for forty years.", 0.4, 2.8),
                ("sami", "Mum...?", 3.6, 4.6)],
         note="Sami freezes as dust falls from the ceiling."),
    shot("s02", "torch_corridor", 5.5, "hallway", "follow", "center",
         cast=[("sami", "center", "walk")], fx=("flicker", "dust"),
         sfx=[("footsteps_slow", 0.3), ("house_creak", 2.5)],
         lines=[("sami", "It's just the pipes. It's just the pipes.", 1.0, 4.8)],
         note="Follow shot behind Sami, torch beam sweeping the walls."),
    shot("s03", "stairs_bulb", 5.5, "stairs", "low", "mid",
         cast=[("sami", "mid", "climb")], fx=("flicker", "dust"),
         sfx=[("bulb_buzz", 0.0), ("footstep_wood", 1.5)],
         lines=[("narrator", "But pipes do not take steps.", 0.8, 3.6)],
         note="Low angle; the bulb dies and returns with Sami halfway up."),
    shot("s04", "open_hatch", 5.0, "attic", "low", "hatch",
         cast=[("sami", "hatch", "peek")], fx=("dust", "fog"),
         sfx=[("hatch_creak", 0.8), ("wind_high", 2.0)],
         lines=[("sami", "Hello? Is someone up here?", 1.2, 4.6)],
         note="Hatch light cuts the dark; dust hangs in the beam."),
    shot("s05", "attic_reveal", 5.5, "attic", "establish", "center",
         cast=[("sami", "center", "walk")], fx=("dust", "fog", "flicker"),
         sfx=[("sting_low", 2.2), ("heartbeat", 3.0)],
         lines=[("narrator", "Someone had been living in the dust.", 0.6, 5.0)],
         note="Wide attic: a small chair, a plate, a dry bed of newspapers."),
    shot("s06", "the_drawing", 6.0, "attic", "close", "chair",
         cast=[("sami", "chair", "kneel")], fx=("dust",),
         sfx=[("paper_touch", 1.0), ("sting_high", 4.2)],
         lines=[("sami", "That's us. But... there's three of us.", 0.9, 4.9)],
         note="Close-up: crayon drawing of two parents and THREE children."),
    shot("s07", "behind_him", 5.0, "attic", "ots", "center",
         cast=[("sami", "center", "freeze"), ("lily", "boxes", "idle")],
         fx=("dust", "fog"), sfx=[("whisper_soft", 1.4), ("sting_low", 3.6)],
         lines=[("lily", "You forgot me.", 1.8, 3.6)],
         note="Over Sami's shoulder: Lily stands between the boxes."),
    shot("s08", "attic_run", 6.0, "attic", "handheld", "hatch",
         cast=[("sami", "center", "run")], fx=("dust", "fog", "flicker"),
         sfx=[("run_wood", 0.2), ("door_slam", 4.4), ("heartbeat", 2.0)],
         lines=[("sami", "Mum! MUM!", 0.6, 2.2), ("narrator", "The hatch closed by itself.", 2.8, 5.4)],
         note="Handheld chase to the hatch; it slams."),
    shot("s09", "cold_hands", 5.0, "bedroom_noor", "close", "bed",
         cast=[("noor", "bed", "sit"), ("sami", "floor", "idle")], fx=("rain",),
         sfx=[("rain_soft", 0.0), ("sting_low", 3.2)],
         lines=[("noor", "Sami, your hands are freezing.", 1.0, 4.2)],
         note="Noor takes his hand; frost creeps across the blanket."),
    shot("s10", "no_upstairs", 6.0, "kitchen", "high", "table",
         cast=[("mira", "table", "sit"), ("sami", "table", "sit")],
         fx=("flicker", "dust"),
         sfx=[("kitchen_hum", 0.0), ("clock_tick", 0.5)],
         lines=[("mira", "Where were you?", 0.7, 2.0),
                ("sami", "Upstairs.", 2.6, 3.6),
                ("mira", "Sami. This house has no upstairs.", 4.2, 5.7)],
         note="High angle breakfast table; Sami's chair faces a blank wall."),
    shot("s11", "no_stairs", 5.5, "hallway", "pull", "stairs",
         cast=[("sami", "center", "look")], fx=("dust", "flicker"),
         sfx=[("sting_high", 3.0), ("house_creak", 1.6)],
         lines=[("narrator", "There was only wallpaper where the stairs had been.", 0.6, 5.1)],
         note="Pull back: the staircase is gone, wallpaper unbroken."),
    ],
    tagline="Episode 2 of 8")

# ===========================================================================
# EPISODE 3 - The Third Child
# ===========================================================================
EP3 = _ep(3, "The Third Child", "the-third-child",
    "At breakfast there are three children at the table. Mira only has two.",
    "sick", {"root": "F2", "tempo": 56, "motif": "music_box"},
    [
    shot("s01", "five_places", 5.5, "kitchen", "high", "table",
         fx=("dawn_light", "dust"), sfx=[("kitchen_hum", 0.0), ("clock_tick", 0.4)],
         lines=[("narrator", "On the seventh morning, the table was set for five.", 0.6, 4.9)],
         note="High angle: five plates, five chairs, morning light."),
    shot("s02", "three_children", 6.0, "kitchen", "medium", "table",
         cast=[("mira", "counter", "idle"), ("noor", "table", "sit"),
               ("sami", "table", "sit"), ("lily", "table", "sit")],
         fx=("dawn_light", "dust"),
         sfx=[("cutlery", 1.2)],
         lines=[("mira", "Noor. Sami... and you.", 0.9, 3.6),
                ("lily", "You made my favourite.", 4.2, 5.6)],
         note="Mira counts the children; the third one answers."),
    shot("s03", "third_plate", 5.5, "kitchen", "ecu", "table",
         cast=[("lily", "table", "sit")], fx=("dawn_light", "dust"),
         sfx=[("sting_low", 2.0), ("flies_buzz", 3.6)],
         lines=[("narrator", "There was a plate Mira had not set.", 0.6, 4.8)],
         note="Extreme close-up: Lily's plate holds wet black earth."),
    shot("s04", "phone_call", 5.0, "hallway", "close", "mirror",
         cast=[("mira", "center", "idle")], fx=("flicker",),
         sfx=[("phone_ring", 0.4), ("phone_click", 1.2)],
         lines=[("mira", "Mum. How many children do I have?", 1.0, 3.8),
                ("narrator", "No answer.", 4.1, 4.9)],
         note="Close-up, phone to ear; the mirror behind her holds three reflections."),
    shot("s05", "three_in_every_photo", 5.5, "living", "medium", "sofa",
         cast=[("mira", "sofa", "kneel")], fx=("dust",),
         sfx=[("paper_touch", 0.6), ("sting_high", 3.4)],
         lines=[("narrator", "In every photograph, there were three.", 0.5, 4.7)],
         note="Photo album: three children in every frame, one face wet."),
    shot("s06", "lily_has_my_room", 6.0, "bedroom_noor", "medium", "bed",
         cast=[("noor", "bed", "sit")], fx=("rain",),
         sfx=[("rain_soft", 0.0)],
         lines=[("noor", "Lily says you gave her my room.", 0.8, 4.0),
                ("narrator", "Noor's room had two beds in it now.", 4.4, 5.8)],
         note="Two beds; the second is neatly made and wet."),
    shot("s07", "always_been_here", 5.5, "bedroom_noor", "low", "floor",
         cast=[("lily", "floor", "sit"), ("noor", "bed", "hide")], fx=("rain", "flicker"),
         sfx=[("whisper_soft", 1.4), ("sting_low", 3.0)],
         lines=[("lily", "She's lying. I've always been here.", 1.0, 4.6)],
         note="Low angle from the floor: Lily looks straight into the lens."),
    shot("s08", "counting_fingers", 5.0, "foyer", "close", "center",
         cast=[("mira", "center", "count")], fx=("dust", "flicker"),
         sfx=[("heartbeat", 0.4), ("clock_tick", 1.4)],
         lines=[("mira", "Two. Two children. I have two.", 0.8, 4.2)],
         note="Close-up on Mira's hands, counting and recounting."),
    shot("s09", "earth_on_the_fork", 5.5, "kitchen", "ecu", "table",
         fx=("dust",), sfx=[("sting_high", 2.4)],
         lines=[("narrator", "The third child ate what the house gave her.", 0.6, 4.9)],
         note="ECU: a fork lifts dark soil to a smiling mouth."),
    shot("s10", "youre_confused", 5.5, "kitchen", "ots", "table",
         cast=[("mira", "table", "sit"), ("lily", "table", "sit")],
         fx=("flicker", "dust"),
         sfx=[("sting_low", 3.2)],
         lines=[("lily", "You're the one who's confused, Mummy.", 0.9, 4.8)],
         note="Over Mira's shoulder: Lily's plate is clean, the fork is gone."),
    shot("s11", "two_reflections", 5.0, "hallway", "ecu", "mirror",
         fx=("flicker", "dust"), sfx=[("whisper_soft", 1.6), ("sting_high", 3.6)],
         lines=[("lily", "One of us isn't real.", 1.2, 4.2)],
         note="Mirror ECU: Mira, Noor, Sami - and one extra reflection."),
    ],
    tagline="Episode 3 of 8")

# ===========================================================================
# EPISODE 4 - Don't Look Through the Window
# ===========================================================================
EP4 = _ep(4, "Don't Look Through the Window", "the-window",
    "Noor sees the third child standing in the garden. Mira sees nothing - until the reflection moves.",
    "cold", {"root": "D2", "tempo": 50, "motif": "glass"},
    [
    shot("s01", "rain_on_glass", 5.0, "bedroom_noor", "close", "window",
         cast=[("noor", "bed", "sit")], fx=("heavy_rain", "fog"),
         sfx=[("rain_loud", 0.0), ("glass_tap", 1.6)],
         lines=[("narrator", "Rule one: never look at the garden after midnight.", 0.5, 4.6)],
         note="Close-up: rain hammers the window; Noor's reflection is a beat late."),
    shot("s02", "she_is_in_the_garden", 6.0, "bedroom_noor", "pov", "window",
         cast=[("noor", "window", "peek")], fx=("heavy_rain", "fog", "lightning"),
         sfx=[("thunder_far", 1.2), ("sting_low", 3.8)],
         lines=[("noor", "Mum... she's in the garden.", 1.4, 4.6)],
         note="First-person through the glass: Lily stands in the rain, looking up."),
    shot("s03", "lily_waves", 5.0, "garden", "low", "lawn",
         cast=[("lily", "lawn", "wave")], fx=("heavy_rain", "fog", "lightning"),
         sfx=[("rain_loud", 0.0), ("sting_high", 2.6)],
         lines=[("lily", "Noor. Come and see.", 1.2, 3.6)],
         note="Low angle in the garden: Lily waves at the window above."),
    shot("s04", "mum_shes_outside", 5.5, "bedroom_noor", "close", "bed",
         cast=[("noor", "bed", "cower"), ("mira", "floor", "idle")], fx=("rain",),
         sfx=[("rain_soft", 0.0), ("heartbeat", 1.0)],
         lines=[("noor", "Mum! She's outside! Don't look at her!", 0.8, 4.6)],
         note="Noor pulls the blanket over her head; Mira looks at the window."),
    shot("s05", "empty_garden", 6.0, "hallway", "track", "center",
         cast=[("mira", "center", "walk")], fx=("flicker", "lightning", "dust"),
         sfx=[("footsteps_slow", 0.3), ("thunder_near", 3.2)],
         lines=[("mira", "There's no one in the garden, Noor.", 0.7, 3.4),
                ("narrator", "Lightning showed her the end of the hallway.", 3.9, 5.7)],
         note="Tracking with Mira; each flash puts Lily closer to the lens."),
    shot("s06", "reflection_hand", 5.5, "bedroom_noor", "close", "window",
         fx=("rain", "reflection"), sfx=[("glass_tap", 2.0), ("sting_low", 4.0)],
         lines=[("mira", "It's only our reflection.", 0.9, 3.4),
                ("narrator", "The reflection had one more hand.", 3.9, 5.2)],
         note="Mira wipes the glass; a small handprint blooms from inside."),
    shot("s07", "behind_you", 5.0, "living", "ots", "window",
         cast=[("mira", "center", "look")], fx=("rain", "fog", "reflection"),
         sfx=[("whisper_soft", 1.2), ("sting_high", 3.4)],
         lines=[("lily", "You're looking the wrong way.", 1.4, 3.8)],
         note="OTS at the window: Lily stands in the reflection, not the garden."),
    shot("s08", "she_was_never_outside", 5.5, "garden", "establish", "lawn",
         fx=("heavy_rain", "fog", "lightning"),
         sfx=[("rain_loud", 0.0), ("thunder_near", 2.8)],
         lines=[("narrator", "She was never outside. She was never outside.", 0.6, 5.0)],
         note="Wide garden: no footprints, only a dry circle in the wet grass."),
    shot("s09", "under_the_blanket", 5.0, "bedroom_noor", "ecu", "bed",
         cast=[("noor", "bed", "hide")], fx=("rain", "flicker"),
         sfx=[("whisper_soft", 0.8), ("breath_shaky", 2.0)],
         lines=[("noor", "One. Two. Three. One. Two. Three.", 1.0, 4.4)],
         note="ECU under the blanket; Noor counts to keep the room the same."),
    shot("s10", "prints_into_the_wall", 6.0, "hallway", "handheld", "mirror",
         fx=("wet", "flicker", "dust"), sfx=[("drip", 0.4), ("sting_low", 3.6)],
         lines=[("narrator", "The wet prints walked into the wall.", 0.8, 5.2)],
         note="Handheld down to the floor: prints climb the wallpaper and stop."),
    shot("s11", "let_me_in", 5.5, "foyer", "ecu", "window",
         fx=("rain", "reflection"), sfx=[("glass_tap", 1.0), ("sting_high", 3.2)],
         lines=[("lily", "Let me in.", 1.2, 3.0)],
         note="ECU on the foyer window: Lily's face pressed from the inside."),
    ],
    tagline="Episode 4 of 8")

# ===========================================================================
# EPISODE 5 - The Voice in the Basement
# ===========================================================================
EP5 = _ep(5, "The Voice in the Basement", "the-basement",
    "Sami hears his own voice under the house. The basement remembers a family that never left.",
    "sick", {"root": "D2", "tempo": 44, "motif": "drone"},
    [
    shot("s01", "locked_from_outside", 5.5, "basement", "establish", "center",
         fx=("dust", "fog", "flicker", "wet"),
         sfx=[("bulb_buzz", 0.0), ("drip", 1.4), ("sting_low", 3.0)],
         lines=[("narrator", "The basement was the only room with a lock on the outside.", 0.5, 5.1)],
         note="Wide basement; the lock is on the corridor side of the door."),
    shot("s02", "his_own_voice", 5.5, "basement", "medium", "center",
         cast=[("sami", "center", "walk")], fx=("dust", "fog"),
         sfx=[("voice_far", 0.6), ("drip", 2.2)],
         lines=[("sami", "Sami... come down.", 1.0, 3.0),
                ("sami", "Who's there?", 3.6, 4.8)],
         note="Sami answers his own voice; his mouth moves a frame late."),
    shot("s03", "tape_recorder", 5.0, "basement", "close", "shelf",
         cast=[("sami", "shelf", "reach")], fx=("dust",),
         sfx=[("tape_click", 0.8), ("tape_hiss", 1.2)],
         lines=[("narrator", "On the shelf, a tape was already turning.", 0.6, 4.4)],
         note="Close-up: tape reels turn; the label reads ALDER 17."),
    shot("s04", "the_old_conversation", 6.0, "basement", "ots", "shelf",
         cast=[("sami", "shelf", "kneel")], fx=("dust", "fog"),
         sfx=[("tape_voice", 1.0), ("sting_low", 4.2)],
         lines=[("narrator", "A mother. A child. The same stairs.", 0.8, 3.4),
                ("lily", "Don't go down there.", 3.9, 5.5)],
         note="OTS: the tape plays a woman and a girl arguing about the drain."),
    shot("s05", "the_other_family", 5.5, "basement", "ecu", "shelf",
         fx=("dust",), sfx=[("paper_touch", 1.0), ("sting_high", 3.2)],
         lines=[("sami", "There are three children in this photo too.", 1.0, 4.6)],
         note="ECU: a soaked family photo, three children, faces scratched out."),
    shot("s06", "the_drain", 6.5, "basement", "low", "drain",
         cast=[("sami", "drain", "kneel")], fx=("wet", "fog", "flicker"),
         sfx=[("drain_gurgle", 1.2), ("heartbeat", 3.0)],
         lines=[("narrator", "The drain was breathing.", 0.6, 4.6)],
         note="Low angle at the drain: black water rises against gravity."),
    shot("s07", "hair_in_the_water", 5.0, "basement", "ecu", "drain",
         fx=("wet", "smoke"), sfx=[("sting_high", 2.0), ("water_rise", 0.6)],
         lines=[("lily", "He's already down here.", 1.6, 4.0)],
         note="ECU: wet hair lifts out of the drain like a hand."),
    shot("s08", "get_away_from_it", 5.0, "stairs", "low", "top",
         cast=[("mira", "top", "look"), ("sami", "foot", "look")], fx=("flicker",),
         sfx=[("door_slam", 1.0), ("heartbeat", 2.2)],
         lines=[("mira", "Sami! Get away from that drain!", 0.8, 3.2)],
         note="Low angle: Mira at the basement door, hammering the lock."),
    shot("s09", "reflection_in_water", 5.5, "basement", "ots", "water",
         cast=[("sami", "water", "look"), ("lily", "drain", "idle")], fx=("wet", "fog"),
         sfx=[("sting_low", 2.6)],
         lines=[("narrator", "In the water, Sami's reflection was a girl.", 0.6, 5.0)],
         note="OTS: Lily stands behind Sami - but only the water sees her."),
    shot("s10", "bulb_dies", 5.5, "basement", "close", "bulb",
         cast=[("lily", "center", "idle")], fx=("flicker", "fog"),
         sfx=[("bulb_pop", 2.4), ("sting_high", 3.6)],
         lines=[("lily", "Now you know my name.", 2.0, 4.2)],
         note="Close-up on the bulb; in the dark, two pale eyes hold the frame."),
    shot("s11", "tape_still_playing", 5.0, "basement", "ecu", "shelf",
         fx=("dust", "fog"), sfx=[("tape_hiss", 0.0), ("knock_three", 2.8)],
         lines=[("narrator", "When Mira reached the basement, the tape was still playing.", 0.5, 4.5)],
         note="ECU: the tape spins; three knocks come from inside the wall."),
    ],
    tagline="Episode 5 of 8")

# ===========================================================================
# EPISODE 6 - The House Has No Exit
# ===========================================================================
EP6 = _ep(6, "The House Has No Exit", "no-exit",
    "Mira tries to leave. Every door opens into the same hallway. The house is not a house.",
    "void", {"root": "C1", "tempo": 60, "motif": "pulse"},
    [
    shot("s01", "were_leaving", 5.0, "foyer", "handheld", "center",
         cast=[("mira", "center", "run"), ("noor", "door", "idle")], fx=("flicker", "dust"),
         sfx=[("keys", 0.4), ("heartbeat", 1.2)],
         lines=[("mira", "We're leaving. Now. Shoes, both of you.", 0.7, 3.8)],
         note="Handheld: Mira drags coats off hooks, keys shaking."),
    shot("s02", "door_loop", 5.5, "foyer", "ots", "door",
         cast=[("mira", "door", "open")], fx=("fog", "flicker"),
         sfx=[("door_open", 1.0), ("sting_low", 2.6)],
         lines=[("mira", "No. No, no, no.", 2.2, 4.4)],
         note="The front door opens onto the same foyer, seen from behind."),
    shot("s03", "corridor_loop", 6.0, "void_hall", "track", "center",
         cast=[("mira", "center", "run"), ("noor", "center", "run")], fx=("flicker", "dust"),
         sfx=[("run_wood", 0.2), ("heartbeat", 2.0), ("sting_low", 4.4)],
         lines=[("noor", "Mum, we passed that door already.", 1.0, 4.2)],
         note="Tracking at a run: the same door, the same mirror, the same three metres."),
    shot("s04", "every_room_same", 5.0, "void_hall", "low", "door_left",
         cast=[("mira", "door_left", "open")], fx=("fog", "flicker"),
         sfx=[("door_open", 0.8), ("sting_high", 2.8)],
         lines=[("narrator", "Every door. Every hallway. The same three metres.", 0.6, 4.6)],
         note="Low angle: behind the door, the hallway continues without a seam."),
    shot("s05", "all_clocks_317", 5.5, "kitchen", "high", "table",
         fx=("flicker", "dust"), sfx=[("clock_tick", 0.3), ("clock_stop", 2.8)],
         lines=[("mira", "It's 3:17. It's always 3:17.", 0.8, 4.2)],
         note="High angle: every clock in the kitchen, oven, microwave, watch: 3:17."),
    shot("s06", "upstairs_door", 5.0, "hallway", "close", "mirror",
         cast=[("noor", "center", "look")], fx=("flicker",),
         sfx=[("sting_low", 2.2)],
         lines=[("noor", "Mum, the front door is upstairs now.", 0.9, 4.0)],
         note="Close-up on Noor; behind her the staircase has returned, upside down."),
    shot("s07", "endless_stairs", 6.0, "stairs", "pov", "top",
         cast=[("mira", "mid", "climb")], fx=("flicker", "dust"),
         sfx=[("footstep_wood", 0.4), ("breath_shaky", 2.0), ("sting_high", 4.6)],
         lines=[("mira", "The door. There's a door at the top.", 0.9, 3.6)],
         note="First-person climb; the landing never gets closer."),
    shot("s08", "window_outside_inside", 5.5, "foyer", "medium", "window",
         cast=[("mira", "window", "reach")], fx=("rain", "reflection"),
         sfx=[("glass_tap", 1.0), ("sting_low", 3.0)],
         lines=[("narrator", "The window looked into the foyer.", 0.6, 4.8)],
         note="Mira opens the window: the same room, from the other side."),
    shot("s09", "what_do_you_want", 5.0, "void_hall", "low", "center",
         cast=[("mira", "center", "cry")], fx=("fog", "flicker"),
         sfx=[("wall_thump", 1.2), ("sting_high", 3.0)],
         lines=[("mira", "What do you want from us?", 0.8, 4.2)],
         note="Low angle: Mira screams at the wallpaper. It breathes."),
    shot("s10", "stop_pretending", 5.5, "void_hall", "ots", "end",
         cast=[("lily", "end", "idle")], fx=("fog", "flicker"),
         sfx=[("whisper_soft", 0.8), ("sting_low", 3.2)],
         lines=[("lily", "For you to stop pretending.", 1.0, 4.6)],
         note="OTS: Lily at the far end of an impossible corridor."),
    shot("s11", "no_out", 6.0, "foyer", "pull", "center",
         cast=[("mira", "center", "kneel"), ("noor", "center", "sit"), ("sami", "center", "sit")],
         fx=("fog", "flicker", "dust"),
         sfx=[("sting_low", 2.4), ("house_breath", 4.2)],
         lines=[("narrator", "There is no out. Only in.", 0.8, 5.2)],
         note="Slow pull-back: the family small in a foyer that is now enormous."),
    ],
    tagline="Episode 6 of 8")

# ===========================================================================
# EPISODE 7 - They Know Your Name
# ===========================================================================
EP7 = _ep(7, "They Know Your Name", "your-name",
    "The children whisper Mira's childhood name. The house finally remembers who she is.",
    "amber", {"root": "D2", "tempo": 42, "motif": "choir"},
    [
    shot("s01", "they_say_mira", 5.5, "kitchen", "high", "table",
         cast=[("noor", "table", "sit"), ("sami", "table", "sit"), ("lily", "table", "sit")],
         fx=("flicker",), sfx=[("whisper_soft", 0.8), ("clock_tick", 0.4)],
         lines=[("noor", "Mira. Mira. Mira.", 1.0, 3.6),
                ("narrator", "No one had called me that since I was nine.", 3.9, 5.2)],
         note="High angle: three children chant without moving their mouths."),
    shot("s02", "how_do_you_know", 5.0, "hallway", "close", "center",
         cast=[("mira", "center", "look")], fx=("flicker", "dust"),
         sfx=[("heartbeat", 1.0)],
         lines=[("mira", "How do you know that name?", 0.8, 3.4)],
         note="Close-up: Mira's face; the wallpaper behind her has ears."),
    shot("s03", "another_little_girl", 5.5, "bedroom_noor", "medium", "bed",
         cast=[("noor", "bed", "sit")], fx=("rain",),
         sfx=[("rain_soft", 0.0), ("sting_low", 3.0)],
         lines=[("noor", "Lily says you had another little girl.", 0.9, 4.6)],
         note="Noor hugs her knees; the second bed is made and dry."),
    shot("s04", "she_says_you_left_her", 5.5, "bedroom_sami", "close", "desk",
         cast=[("sami", "desk", "idle")], fx=("dust",),
         sfx=[("paper_touch", 0.6), ("sting_high", 3.4)],
         lines=[("sami", "She says you left her in the dark.", 0.9, 4.6)],
         note="Sami draws the same family portrait, over and over."),
    shot("s05", "birth_certificate", 6.0, "attic", "close", "boxes",
         cast=[("mira", "boxes", "kneel")], fx=("dust", "fog"),
         sfx=[("box_open", 1.0), ("sting_low", 3.6)],
         lines=[("mira", "Lily Ward. Born... 3:17 in the morning.", 0.9, 4.6)],
         note="Close-up: a birth certificate, a hospital bracelet, a tiny sock."),
    shot("s06", "i_lost_you", 5.0, "attic", "ecu", "center",
         cast=[("mira", "center", "cry")], fx=("dust", "fog"),
         sfx=[("breath_shaky", 1.0), ("sting_high", 3.4)],
         lines=[("mira", "I didn't leave you. I lost you.", 0.8, 4.2)],
         note="ECU: Mira's hands around a photograph, tears on the glass."),
    shot("s07", "you_locked_the_door", 5.5, "attic", "ots", "center",
         cast=[("lily", "boxes", "idle"), ("mira", "center", "kneel")], fx=("fog", "dust"),
         sfx=[("whisper_soft", 1.0), ("sting_low", 3.6)],
         lines=[("lily", "You locked the door and went back to sleep.", 0.9, 4.9)],
         note="OTS: Lily behind Mira, hair dripping on the attic floor."),
    shot("s08", "knocking_inside", 5.0, "foyer", "medium", "door",
         fx=("flicker", "dust"), sfx=[("knock_three", 1.4), ("knock_three", 3.6)],
         lines=[("narrator", "At 3:17, the knocking started again.", 0.6, 4.4)],
         note="The sound comes from inside the walls, not the door."),
    shot("s09", "say_her_name", 5.5, "hallway", "low", "center",
         cast=[("noor", "center", "idle"), ("sami", "center", "idle"), ("lily", "center", "idle")],
         fx=("flicker", "dust"), sfx=[("whisper_soft", 0.6), ("sting_high", 3.4)],
         lines=[("lily", "Say her name, Mummy.", 0.9, 3.8),
                ("narrator", "They wanted me to say it out loud.", 4.0, 5.2)],
         note="Low angle: the three children in a line, holding hands."),
    shot("s10", "lily", 5.0, "stairs", "close", "mid",
         cast=[("mira", "mid", "idle")], fx=("flicker",),
         sfx=[("sting_low", 0.8), ("bulb_pop", 3.4)],
         lines=[("mira", "Lily.", 1.2, 2.0)],
         note="Close-up: Mira says the name. Every light dies on the L."),
    shot("s11", "now_say_mine", 6.5, "bedroom_noor", "ecu", "bed",
         cast=[("lily", "bed", "sit")], fx=("rain", "fog", "flicker"),
         sfx=[("sting_high", 2.0), ("whisper_soft", 4.2)],
         lines=[("lily", "Now say mine.", 2.2, 4.0),
                ("narrator", "Noor's bed was empty.", 4.6, 6.2)],
         note="ECU: Lily in Noor's bed, smiling. The other bed is empty."),
    ],
    tagline="Episode 7 of 8")

# ===========================================================================
# EPISODE 8 - 3:17 AM - The Final Truth
# ===========================================================================
EP8 = _ep(8, "3:17 AM \u2013 The Final Truth", "final-truth",
    "Mira learns what knocked. To free her children she must give up the one she lost.",
    "dawn", {"root": "D2", "tempo": 46, "motif": "requiem"},
    [
    shot("s01", "every_house_wakes", 4.8, "ext_house", "establish", "street",
         fx=("fog", "lightning", "rain"),
         sfx=[("rain_soft", 0.0), ("thunder_far", 2.0), ("clock_tick", 3.2)],
         lines=[("narrator", "At 3:17, every house on Alder Lane wakes up.", 0.5, 4.6)],
         note="Wide street: every porch light flickers on at once."),
    shot("s02", "the_knock_inside", 4.8, "foyer", "medium", "door",
         cast=[("mira", "center", "walk")], fx=("flicker", "dust"),
         sfx=[("knock_three", 1.2), ("knock_three", 3.4)],
         lines=[("mira", "It's coming from inside the door.", 0.9, 4.0)],
         note="Mira presses her ear to the door; the wood knocks back."),
    shot("s03", "you_were_the_knock", 5.5, "foyer", "ots", "center",
         cast=[("mira", "center", "idle"), ("lily", "door", "idle")], fx=("fog", "flicker"),
         sfx=[("sting_low", 2.2)],
         lines=[("lily", "The knock was never outside.", 0.9, 3.6),
                ("lily", "It was you, knocking from the inside.", 4.0, 5.2)],
         note="OTS: Lily stands where the door should be."),
    shot("s04", "the_night_she_died", 4.9, "stairs", "low", "mid",
         cast=[("mira", "mid", "sit")], fx=("fog", "dust"),
         sfx=[("sting_low", 1.0), ("breath_shaky", 2.4)],
         lines=[("narrator", "Eight years ago, Mira locked a door and slept.", 0.7, 4.6)],
         note="Low angle on the stairs; the wallpaper becomes a hospital corridor."),
    shot("s05", "the_truth", 5.8, "attic", "close", "boxes",
         cast=[("mira", "boxes", "kneel"), ("lily", "boxes", "idle")], fx=("dust", "fog"),
         sfx=[("heartbeat", 0.8), ("sting_high", 3.8)],
         lines=[("mira", "You've been keeping us here.", 0.9, 3.4),
                ("lily", "I've been keeping you together.", 3.9, 5.6)],
         note="Close two-shot: Mira and Lily, foreheads touching."),
    shot("s06", "let_me_go", 4.8, "attic", "ecu", "center",
         cast=[("mira", "center", "cry")], fx=("dust", "fog"),
         sfx=[("sting_low", 1.4), ("breath_shaky", 2.0)],
         lines=[("mira", "I have to let you go.", 0.9, 4.4)],
         note="ECU: Mira's hand opens; a small wet hand slips out of it."),
    shot("s07", "say_goodbye", 4.4, "attic", "ots", "center",
         cast=[("lily", "center", "idle"), ("mira", "center", "kneel")], fx=("fog", "dust"),
         sfx=[("whisper_soft", 1.2), ("sting_high", 3.4)],
         lines=[("lily", "Then say goodbye properly.", 1.0, 3.8)],
         note="Lily smiles for the first time. The attic fills with dawn."),
    shot("s08", "front_door_opens", 5.6, "foyer", "medium", "door",
         cast=[("mira", "center", "open"), ("noor", "center", "idle"), ("sami", "center", "idle")],
         fx=("fog", "dust"), sfx=[("door_open", 1.4), ("dawn_chime", 2.6)],
         lines=[("mira", "Go. Both of you. Don't look back.", 0.9, 4.0)],
         note="The door opens onto real daylight for the first time."),
    shot("s09", "cant_leave_me_twice", 4.7, "ext_house", "low", "porch",
         cast=[("mira", "porch", "idle")], fx=("fog", "dawn_light"),
         sfx=[("sting_low", 2.0)],
         lines=[("lily", "You can't leave me twice.", 1.2, 4.2)],
         note="Low angle on the porch: Lily's shadow holds Mira's ankles."),
    shot("s10", "the_door_closes", 5.7, "ext_house", "establish", "porch",
         cast=[("noor", "lawn", "cry"), ("sami", "lawn", "cry")], fx=("fog", "lightning"),
         sfx=[("door_slam", 2.0), ("thunder_near", 3.6), ("sting_low", 1.0)],
         lines=[("noor", "MUM!", 0.6, 1.6),
                ("narrator", "The house took its third child back.", 2.4, 5.4)],
         note="Wide: the door closes; the two children beat on it in the rain."),
    shot("s11", "the_next_family", 5.0, "ext_house", "push", "window_up",
         fx=("lightning", "fog", "rain"),
         sfx=[("knock_three", 3.0), ("sting_high", 4.4)],
         lines=[("narrator", "Six days later, a new family moved into 17 Alder Lane.", 0.6, 4.4)],
         note="Push-in on the upstairs window: Lily watches the next family arrive."),
    shot("s12", "three_seventeen_again", 4.0, "ext_house", "ecu", "window_up",
         fx=("rain", "lightning"),
         sfx=[("knock_three", 1.4), ("sting_high", 3.8)],
         lines=[("lily", "They're home.", 1.4, 2.8)],
         note="ECU: Lily smiles; behind the lens, something knocks three times."),
    ],
    tagline="Episode 8 of 8 \u00b7 The End... For Now")


EPISODES = [EP1, EP2, EP3, EP4, EP5, EP6, EP7, EP8]
EPISODE_BY_NUM = {e["num"]: e for e in EPISODES}


# ---------------------------------------------------------------------------
# Directed camera notes
# ---------------------------------------------------------------------------
# Default presets cover most shots.  The entries below are the ones where the
# geometry demands a specific camera: wall-mounted targets (mirrors, clocks,
# upstairs windows), group shots that need a wider lens, POV shots, and the
# establishing shots that must show a whole house or garden.  ``from``/``to``
# are world-space camera positions; ``aim`` is the look-at point.
SHOT_PATCHES = {
    (1, "s01"): {"cam_opts": {"from": (5.2, -11.8, 4.3), "to": (4.2, -10.2, 3.8),
                              "aim": (0.0, 3.4, 3.5), "lens": 26, "fstop": 5.6}},
    (1, "s06"): {"cam_opts": {"from": (0.9, 0.6, 0.42), "to": (0.6, 0.9, 0.46),
                              "aim": (0.1, 2.3, 0.55), "lens": 30, "fstop": 4.0}},
    (1, "s08"): {"cam_opts": {"from": (0.9, -0.8, 0.45), "to": (0.7, -0.5, 0.55),
                              "aim": (0.0, 4.0, 3.55), "lens": 26, "fstop": 4.0}},
    (1, "s09"): {"target": "clock", "cam_opts": {
        "from": (0.25, 6.65, 1.72), "to": (0.2, 6.8, 1.76),
        "aim": (0.0, 7.94, 2.25), "lens": 85, "fstop": 2.8}},
    (1, "s10"): {"cam_opts": {"from": (1.15, 0.7, 4.95), "to": (3.2, -7.8, 4.2),
                              "aim": (1.15, 3.36, 4.95), "lens": 35, "fstop": 4.5}},
    (1, "s11"): {"cast": [("lily", "window_up", "idle", 0.0)],
                 "cam_opts": {"from": (1.15, 1.7, 4.95), "to": (1.15, 2.0, 4.95),
                              "aim": (1.15, 3.3, 4.95), "lens": 70, "fstop": 2.4}},

    (2, "s07"): {"cam_opts": {"from": (0.55, -1.5, 1.62), "to": (0.5, -1.3, 1.62),
                              "aim": (0.9, 1.7, 1.15), "lens": 35, "fstop": 2.8}},
    (2, "s11"): {"target": "center", "cam_opts": {
        "from": (0.4, -0.4, 1.55), "to": (0.2, -2.6, 1.6),
        "lens": 30, "fstop": 4.0}},

    (3, "s02"): {"cam_opts": {"from": (0.5, -3.4, 1.85), "to": (0.4, -3.1, 1.75),
                              "aim": (-0.55, 1.5, 1.05), "lens": 20, "fstop": 5.6}},
    (3, "s03"): {"cam_opts": {"from": (0.25, 0.25, 1.45), "to": (0.2, 0.35, 1.4),
                              "lens": 40, "fstop": 2.8}},
    (3, "s04"): {"target": "center", "cam_opts": {
        "from": (-0.25, -1.6, 1.5), "to": (-0.1, -1.2, 1.5),
        "lens": 50, "fstop": 2.2}},
    (3, "s09"): {"cam_opts": {"from": (0.18, 0.25, 1.45), "to": (0.14, 0.35, 1.42),
                              "aim": (0.0, 1.35, 0.86), "lens": 70, "fstop": 2.2}},
    (3, "s11"): {"cam_opts": {"from": (-0.55, 1.95, 1.55), "to": (-0.35, 2.05, 1.55),
                              "aim": (1.41, 2.1, 1.55), "lens": 40, "fstop": 2.8}},

    (4, "s01"): {"target": "bed", "cam_opts": {
        "from": (0.1, -1.2, 1.55), "to": (0.1, -0.8, 1.5),
        "aim": (0.1, 2.5, 1.2), "lens": 18, "fstop": 4.0}},
    (4, "s02"): {"env": "garden", "target": "lawn", "cam": "pov",
                 "cast": [("lily", "lawn", "wave", 0.0)],
                 "cam_opts": {"from": (1.8, -1.5, 1.9), "to": (1.8, -1.3, 1.9),
                              "aim": (0.1, 2.2, 0.9), "lens": 40, "fstop": 2.8}},
    (4, "s03"): {"cam_opts": {"from": (1.9, 4.9, 1.05), "to": (1.6, 4.4, 1.1),
                              "aim": (0.6, -0.6, 2.1), "lens": 26, "fstop": 4.0}},
    (4, "s08"): {"cam_opts": {"from": (3.6, 7.4, 3.6), "to": (3.0, 6.4, 3.3),
                              "aim": (0.0, 2.0, 0.35), "lens": 26, "fstop": 5.6}},
    (4, "s09"): {"cam_opts": {"lens": 55, "fstop": 2.2}},
    (4, "s10"): {"cam_opts": {"from": (0.2, 0.8, 1.7), "to": (0.6, 1.6, 0.9),
                              "aim": (1.35, 2.3, 0.7), "lens": 32, "fstop": 2.8,
                              "shake": 0.03}},
    (4, "s11"): {"cam_opts": {"from": (2.15, 3.0, 1.55), "to": (2.25, 3.3, 1.55),
                              "aim": (2.35, 4.04, 1.55), "lens": 45, "fstop": 2.4}},

    (5, "s07"): {"cam_opts": {"from": (1.42, 0.55, 1.1), "to": (1.5, 0.7, 1.0),
                              "aim": (1.5, 2.1, 0.12), "lens": 55, "fstop": 2.8}},
    (5, "s08"): {"cam_opts": {"from": (0.9, -0.8, 0.45), "to": (0.7, -0.5, 0.55),
                              "aim": (0.0, 4.0, 3.55), "lens": 26, "fstop": 4.0}},
    (5, "s09"): {"cam_opts": {"from": (1.2, -0.9, 1.66), "to": (1.25, -0.6, 1.64),
                              "aim": (1.35, 1.8, 0.7), "lens": 32, "fstop": 2.8}},
    (5, "s10"): {"target": "center", "cam_opts": {
        "from": (0.65, -1.5, 1.4), "to": (0.5, -1.2, 1.4),
        "aim": (0.05, 2.0, 1.15), "lens": 32, "fstop": 2.8}},

    (6, "s06"): {"target": "center", "cam_opts": {
        "from": (-0.15, -1.2, 1.3), "to": (-0.1, -1.0, 1.3),
        "lens": 50, "fstop": 2.2}},
    (6, "s07"): {"cast": [], "cam_opts": {
        "from": (0.0, 0.2, 1.35), "to": (0.0, 0.9, 2.0),
        "aim": (0.0, 4.2, 4.15), "lens": 22, "fstop": 4.0}},
    (6, "s10"): {"cam_opts": {"from": (0.2, 1.2, 1.55), "to": (0.1, 1.9, 1.55),
                              "aim": (0.0, 6.5, 1.05), "lens": 35, "fstop": 2.8}},
    (6, "s11"): {"cam_opts": {"from": (0.35, -1.0, 1.65), "to": (0.3, -3.3, 1.95),
                              "aim": (0.0, 0.7, 0.95), "lens": 18, "fstop": 4.0}},

    (7, "s06"): {"cam_opts": {"lens": 55, "fstop": 2.4}},
    (7, "s11"): {"cam_opts": {"lens": 50, "fstop": 2.2}},

    (8, "s01"): {"cam_opts": {"from": (-5.2, -13.5, 4.6), "to": (-4.3, -12.0, 4.2),
                              "aim": (0.0, 3.2, 3.5), "lens": 24, "fstop": 5.6}},
    (8, "s03"): {"cam_opts": {"from": (0.9, -1.9, 1.65), "to": (0.8, -1.6, 1.65),
                              "aim": (0.0, 2.3, 1.15), "lens": 32, "fstop": 2.8}},
    (8, "s05"): {"cam_opts": {"from": (1.7, -1.0, 1.5), "to": (1.5, -0.7, 1.5),
                              "aim": (1.3, 1.65, 1.05), "lens": 40, "fstop": 2.8}},
    (8, "s06"): {"cam_opts": {"lens": 55, "fstop": 2.4}},
    (8, "s08"): {"cast": [("mira", "door", "open", 0.0), ("noor", "door", "idle", 0.0),
                          ("sami", "door", "idle", 0.0)],
                 "cam_opts": {"from": (0.4, -0.5, 1.6), "to": (0.35, -0.2, 1.6),
                              "aim": (0.0, 2.7, 1.0), "lens": 24, "fstop": 4.0}},
    (8, "s09"): {"cam_opts": {"from": (-1.2, 0.5, 0.45), "to": (-1.0, 0.7, 0.5),
                              "aim": (0.4, 1.8, 1.15), "lens": 28, "fstop": 3.5}},
    (8, "s10"): {"cam_opts": {"from": (4.8, -10.5, 3.7), "to": (3.8, -9.2, 3.3),
                              "aim": (0.0, 0.2, 1.6), "lens": 28, "fstop": 5.6}},
    (8, "s11"): {"cam_opts": {"from": (1.15, -2.5, 4.55), "to": (1.15, 0.7, 4.85),
                              "aim": (1.15, 3.36, 4.95), "lens": 45, "fstop": 3.2}},
    (8, "s12"): {"cast": [("lily", "window_up", "idle", 0.0)],
                 "cam_opts": {"from": (1.15, 1.8, 4.95), "to": (1.15, 2.0, 4.95),
                              "aim": (1.15, 3.3, 4.95), "lens": 60, "fstop": 2.4}},
}


def _apply_patches():

    for (ep_num, sid), patch in SHOT_PATCHES.items():
        s = next(x for x in EPISODE_BY_NUM[ep_num]["shots"] if x["id"] == sid)
        for key, val in patch.items():
            if key == "cam_opts":
                s.setdefault("cam_opts", {}).update(val)
            elif key == "cast":
                cs = []
                for c in val:
                    d = {"who": c[0], "at": c[1], "action": c[2],
                         "facing": (c[3] if len(c) > 3 else 0.0)}
                    if len(c) > 4:
                        d["dx"] = c[4]
                    cs.append(d)
                s["cast"] = cs
            else:
                s[key] = val


# second-pass direction after visual QC of the smoke stills
SHOT_PATCHES.update({
    (1, "s09"): {"target": "clock", "cam_opts": {
        "from": (0.35, 5.95, 1.78), "to": (0.3, 6.15, 1.82),
        "aim": (0.0, 7.94, 2.25), "lens": 70, "fstop": 2.8}},
    (1, "s11"): {"cast": [("lily", "window_up", "idle", 0.0, -0.27)],
                 "cam_opts": {"from": (0.88, 1.55, 5.10), "to": (0.88, 1.85, 5.10),
                              "aim": (0.88, 3.3, 5.10), "lens": 50, "fstop": 2.4}},
    (2, "s04"): {"cam_opts": {"from": (0.6, -2.6, 0.45), "to": (0.4, -2.3, 0.5),
                              "aim": (0.0, -1.6, 1.0), "lens": 24, "fstop": 3.5}},
    (2, "s06"): {"cam_opts": {"lens": 45, "fstop": 2.2}},
    (2, "s07"): {"cam_opts": {"from": (0.45, -0.7, 1.62), "to": (0.4, -0.55, 1.62),
                              "aim": (0.9, 1.7, 1.12), "lens": 24, "fstop": 2.8}},
    (2, "s08"): {"cam_opts": {"from": (0.8, -0.4, 1.8), "to": (0.6, -2.0, 1.2),
                              "aim": (0.0, -1.4, 0.9), "lens": 28, "fstop": 3.0,
                              "shake": 0.03}},
    (3, "s03"): {"cam_opts": {"from": (0.45, 0.25, 1.15), "to": (0.55, 0.35, 1.1),
                              "aim": (0.62, 1.35, 0.95), "lens": 45, "fstop": 2.8}},
    (3, "s04"): {"target": "center"},
    (4, "s03"): {"cam_opts": {"from": (1.6, 4.0, 1.2), "to": (1.3, 3.6, 1.15),
                              "aim": (0.5, -0.6, 2.0), "lens": 26, "fstop": 4.0}},
    (4, "s06"): {"cam_opts": {"from": (0.7, 2.0, 1.7), "to": (0.9, 2.4, 1.65),
                              "aim": (1.0, 3.16, 1.65), "lens": 45, "fstop": 4.0}},
    (4, "s07"): {"cam_opts": {"from": (0.35, -1.2, 1.55), "to": (0.2, -0.8, 1.55),
                              "aim": (1.6, 2.0, 1.35), "lens": 26, "fstop": 2.8}},
    (4, "s10"): {"cam_opts": {"from": (0.0, 0.8, 1.7), "to": (0.5, 1.5, 0.9),
                              "aim": (1.35, 2.3, 0.45), "lens": 28, "fstop": 3.5,
                              "shake": 0.03}},
    (4, "s11"): {"cast": [("lily", "window_face", "idle", 0.0)],
                 "cam_opts": {"from": (2.1, 2.55, 1.1), "to": (2.15, 2.75, 1.1),
                              "aim": (2.25, 4.04, 1.2), "lens": 40, "fstop": 2.8}},
    (5, "s01"): {"cam_opts": {"from": (2.2, -2.4, 1.6), "to": (1.8, -2.0, 1.5),
                              "aim": (-0.3, 1.2, 1.0), "lens": 24, "fstop": 4.0}},
    (5, "s03"): {"target": "center", "cast": [("sami", "center", "reach", 0.0)],
                 "cam_opts": {"lens": 50, "fstop": 2.4}},
    (5, "s04"): {"cast": [("sami", "center", "kneel", 0.0)]},
    (5, "s05"): {"cam_opts": {"from": (-2.0, 0.2, 1.2), "to": (-2.0, 0.4, 1.2),
                              "aim": (-2.0, 1.75, 1.2), "lens": 45, "fstop": 3.2}},
    (5, "s07"): {"cam_opts": {"from": (1.25, 0.2, 0.9), "to": (1.35, 0.35, 0.85),
                              "aim": (1.5, 2.1, 0.05), "lens": 50, "fstop": 4.0}},
    (5, "s09"): {"cam_opts": {"from": (1.0, -0.4, 1.66), "to": (1.05, -0.2, 1.64),
                              "aim": (1.35, 1.8, 0.7), "lens": 26, "fstop": 2.8}},
    (5, "s10"): {"target": "center", "cam_opts": {
        "from": (1.6, -1.2, 1.4), "to": (1.4, -0.9, 1.4),
        "aim": (0.0, 1.2, 1.1), "lens": 30, "fstop": 2.8}},
    (5, "s11"): {"cam_opts": {"from": (-2.0, 0.2, 1.2), "to": (-2.0, 0.4, 1.2),
                              "aim": (-2.0, 1.75, 1.2), "lens": 45, "fstop": 3.2}},
    (6, "s01"): {"cam_opts": {"from": (0.9, -2.6, 1.75), "to": (0.7, -2.3, 1.65),
                              "aim": (-0.2, 1.4, 1.15), "lens": 24, "fstop": 4.0}},
    (6, "s03"): {"cam_opts": {"lens": 26, "back": 2.6, "side": 0.2, "fstop": 3.5}},
    (6, "s07"): {"cast": [], "cam_opts": {
        "from": (0.0, 0.2, 1.55), "to": (0.0, 0.9, 2.1),
        "aim": (0.0, 4.2, 2.9), "lens": 20, "fstop": 4.0}},
    (7, "s04"): {"target": "floor", "cam": "medium",
                 "cast": [("sami", "floor", "idle", 0.0)],
                 "cam_opts": {"lens": 45, "fstop": 2.8}},
    (8, "s02"): {"cast": [("mira", "door", "look", 0.0)],
                 "cam_opts": {"from": (0.6, 0.1, 1.55), "to": (0.45, 0.5, 1.55),
                              "lens": 28, "fstop": 2.8}},
    (8, "s05"): {"cam_opts": {"lens": 36, "fstop": 2.8}},
    (8, "s11"): {"cam_opts": {"from": (1.15, -3.0, 4.5), "to": (1.15, 0.4, 4.85),
                              "aim": (1.15, 3.36, 4.95), "lens": 55, "fstop": 3.2}},
    (8, "s07"): {"cam_opts": {"from": (0.9, -0.9, 1.5), "to": (0.8, -0.6, 1.5),
                              "aim": (0.0, 0.8, 1.05), "lens": 28, "fstop": 2.8}},
    (8, "s12"): {"cast": [("lily", "window_up", "idle", 0.0, -0.27)],
                 "cam_opts": {"from": (0.88, 1.55, 5.10), "to": (0.88, 1.85, 5.10),
                              "aim": (0.88, 3.3, 5.10), "lens": 50, "fstop": 2.4}},
})

# third-pass direction after visual QC of the second smoke run: wider ECUs,
# clear sight lines past chairs/porches, readable inserts, full-face framing.
SHOT_PATCHES.update({
    (1, "s02"): {"cam_opts": {"from": (0.85, 0.55, 1.55), "to": (0.5, 0.9, 1.55),
                              "aim": (0.0, 2.7, 1.25), "lens": 38, "fstop": 3.2}},
    (1, "s06"): {"cam_opts": {"from": (1.7, -0.9, 0.40), "to": (1.4, -0.4, 0.45),
                              "aim": (0.0, 3.2, 1.35), "lens": 26, "fstop": 5.6}},
    (1, "s08"): {"cam_opts": {"from": (1.1, -1.2, 0.5), "to": (0.9, -0.8, 0.6),
                              "aim": (0.0, 3.4, 2.7), "lens": 26, "fstop": 4.0}},
    (1, "s11"): {"cast": [("lily", "window_up", "idle", 0.0, -0.27)],
                 "cam_opts": {"from": (0.88, 1.35, 5.12), "to": (0.88, 1.70, 5.12),
                              "aim": (0.88, 2.85, 5.28), "lens": 34, "fstop": 2.4}},
    (2, "s08"): {"cam_opts": {"from": (1.2, 2.3, 1.7), "to": (0.9, 1.4, 1.45),
                              "aim": (0.0, 0.1, 1.05), "lens": 28, "fstop": 3.0,
                              "shake": 0.03}},
    (3, "s03"): {"cam_opts": {"from": (0.6, -0.55, 1.12), "to": (0.65, -0.3, 1.08),
                              "aim": (0.05, 0.66, 0.95), "lens": 42, "fstop": 2.8}},
    (3, "s09"): {"cam_opts": {"from": (-1.6, -0.7, 1.3), "to": (-1.4, -0.5, 1.25),
                              "aim": (0.2, 1.4, 0.95), "lens": 32, "fstop": 3.2}},
    (3, "s10"): {"cam_opts": {"from": (1.7, -1.0, 1.75), "to": (1.5, -0.6, 1.65),
                              "aim": (0.0, 0.66, 1.05), "lens": 28, "fstop": 3.2}},
    (3, "s11"): {"cam_opts": {"from": (-0.8, 0.5, 1.55), "to": (-0.45, 0.8, 1.6),
                              "aim": (1.41, 2.1, 1.5), "lens": 30, "fstop": 2.8}},
    (4, "s04"): {"target": "bed", "cam_opts": {
        "from": (-0.5, 0.5, 1.5), "to": (-0.6, 0.75, 1.45),
        "aim": (-0.5, 1.9, 1.26), "lens": 36, "fstop": 2.4}},
    (4, "s03"): {"cam_opts": {"from": (1.9, 0.6, 0.5), "to": (1.6, 0.9, 0.55),
                              "aim": (0.0, 2.2, 1.0), "lens": 28, "fstop": 4.0}},
    (4, "s07"): {"target": "window", "cam_opts": {
        "from": (-1.3, -1.5, 1.55), "to": (-0.9, -1.0, 1.55),
        "aim": (0.9, 1.5, 1.2), "lens": 28, "fstop": 2.8}},
    (4, "s08"): {"cam_opts": {"from": (3.4, -3.4, 2.5), "to": (2.9, -2.2, 2.1),
                              "aim": (0.0, 3.2, 1.1), "lens": 26, "fstop": 5.6}},
    (4, "s09"): {"cam_opts": {"from": (-0.15, 0.35, 1.4), "to": (-0.2, 0.6, 1.4),
                              "aim": (-0.5, 1.9, 1.26), "lens": 34, "fstop": 2.2}},
    (4, "s10"): {"cam_opts": {"from": (0.0, 0.8, 1.7), "to": (0.4, 1.4, 1.1),
                              "aim": (1.4, 2.1, 1.3), "lens": 30, "fstop": 2.8,
                              "shake": 0.03}},
    (4, "s11"): {"cast": [("lily", "window_face", "idle", 0.0)],
                 "cam_opts": {"from": (2.12, 1.9, 1.12), "to": (2.18, 2.2, 1.12),
                              "aim": (2.25, 3.62, 1.08), "lens": 36, "fstop": 2.4}},
    (5, "s01"): {"cam_opts": {"from": (2.2, 0.2, 1.95), "to": (1.9, 0.5, 1.85),
                              "aim": (-1.0, 2.3, 0.85), "lens": 20, "fstop": 4.0}},
    (5, "s04"): {"cast": [("sami", "shelf", "kneel", 0.0)]},
    (5, "s05"): {"cam_opts": {"from": (-1.3, 0.35, 1.35), "to": (-1.6, 0.65, 1.35),
                              "aim": (-2.0, 1.72, 1.3), "lens": 38, "fstop": 3.2}},
    (5, "s07"): {"fx": ("wet",),
                 "cam_opts": {"from": (1.5, 0.55, 1.35), "to": (1.5, 0.78, 1.25),
                              "aim": (1.5, 2.1, 0.10), "lens": 38, "fstop": 4.0}},
    (5, "s10"): {"cast": [("lily", "bulb", "idle", 0.0)],
                 "cam_opts": {"lens": 40, "fstop": 2.4}},
    (5, "s11"): {"cam_opts": {"from": (-1.3, 0.35, 1.35), "to": (-1.6, 0.65, 1.35),
                              "aim": (-2.0, 1.72, 1.3), "lens": 38, "fstop": 3.2}},
    (7, "s01"): {"cam_opts": {"from": (1.7, -2.9, 2.0), "to": (1.55, -2.6, 1.92),
                              "aim": (0.0, 0.8, 0.78), "lens": 26, "fstop": 4.0}},
    (7, "s05"): {"cam_opts": {"lens": 42, "fstop": 2.6}},
    (7, "s08"): {"cam_opts": {"from": (0.75, 0.1, 1.5), "to": (0.45, -0.4, 1.45),
                              "aim": (0.0, 2.7, 1.25), "lens": 34, "fstop": 4.0}},
    (8, "s04"): {"cam_opts": {"from": (0.0, -0.7, 0.95), "to": (0.0, -0.1, 1.25),
                              "aim": (0.0, 2.0, 2.05), "lens": 24, "fstop": 3.5}},
    (8, "s05"): {"cam_opts": {"from": (1.7, -1.1, 1.5), "to": (1.5, -0.8, 1.5),
                              "aim": (1.3, 1.65, 1.12), "lens": 30, "fstop": 2.8}},
    (8, "s07"): {"cam_opts": {"from": (0.9, -0.9, 1.5), "to": (0.8, -0.6, 1.5),
                              "aim": (0.0, 0.8, 1.05), "lens": 28, "fstop": 2.8}},
    (8, "s12"): {"cast": [("lily", "window_up", "idle", 0.0, -0.27)],
                 "cam_opts": {"from": (0.88, 1.35, 5.12), "to": (0.88, 1.70, 5.12),
                              "aim": (0.88, 2.85, 5.28), "lens": 34, "fstop": 2.4}},
})


_apply_patches()


def all_shots(ep_num: int | None = None):
    eps = [EPISODE_BY_NUM[ep_num]] if ep_num else EPISODES
    for e in eps:
        for s in e["shots"]:
            yield e, s


def lines_for(ep_num: int):
    out = []
    for _e, s in all_shots(ep_num):
        out.extend(s["lines"])
    return out


def shot_by_id(ep_num: int, sid: str):
    for s in EPISODE_BY_NUM[ep_num]["shots"]:
        if s["id"] == sid:
            return s
    raise KeyError(f"{ep_num}/{sid}")


def validate() -> list[str]:
    """Pure structural validation, returns a list of human-readable errors."""
    errs = []
    if len(EPISODES) != 8:
        errs.append(f"expected 8 episodes, got {len(EPISODES)}")
    for e in EPISODES:
        if abs(e["duration_s"] - EPISODE_SECONDS) > 1e-6:
            errs.append(f"ep{e['num']}: duration {e['duration_s']} != 60")
        if e["frame_count"] != EPISODE_FRAMES:
            errs.append(f"ep{e['num']}: {e['frame_count']} frames != {EPISODE_FRAMES}")
        t = 0.0
        seen = set()
        for s in e["shots"]:
            sid = f"e{e['num']}{s['id']}"
            if s["id"] in seen:
                errs.append(f"{sid}: duplicate shot id")
            seen.add(s["id"])
            if abs(s["start_s"] - t) > 1e-6:
                errs.append(f"{sid}: gap/overlap at {s['start_s']} (expected {t:.3f})")
            t += s["dur"]
            if s["env"] not in ENV_MARKS:
                errs.append(f"{sid}: unknown env {s['env']}")
            if s["target"] not in ENV_MARKS.get(s["env"], {}):
                errs.append(f"{sid}: unknown mark {s['target']} in {s['env']}")
            if s["cam"] not in CAMERA_PRESETS:
                errs.append(f"{sid}: unknown camera preset {s['cam']}")
            for c in s["cast"]:
                if c["who"] not in CAST:
                    errs.append(f"{sid}: unknown character {c['who']}")
                elif c["at"] not in ENV_MARKS.get(s["env"], {}):
                    errs.append(f"{sid}: unknown mark {c['at']} for {c['who']}")
                if c["action"] not in ACTIONS:
                    errs.append(f"{sid}: unknown action {c['action']}")
            for f in s["fx"]:
                if f not in FX_KEYS and f != "dawn_light":
                    errs.append(f"{sid}: unknown fx {f}")
            for ln in s["lines"]:
                if ln["speaker"] not in VOICES:
                    errs.append(f"{sid}: unknown speaker {ln['speaker']}")
                if not (0 <= ln["start"] < ln["end"] <= s["dur"] + 1e-6):
                    errs.append(f"{sid}: line outside shot {ln['start']}..{ln['end']}")
                if ln["abs_end"] - ln["abs_start"] < 0.45:
                    errs.append(f"{sid}: line too short: {ln['text'][:30]!r}")
            # voice collisions on the global episode timeline
            for a in s["lines"]:
                for b in s["lines"]:
                    if a is b:
                        continue
                    if a["abs_start"] < b["abs_end"] - 0.02 and b["abs_start"] < a["abs_end"] - 0.02:
                        errs.append(f"{sid}: overlapping lines {a['text'][:20]!r} / {b['text'][:20]!r}")
        if abs(t - EPISODE_SECONDS) > 1e-6:
            errs.append(f"ep{e['num']}: shots sum to {t}, not 60")
    return errs


def episode_json(ep_num: int) -> dict:
    e = EPISODE_BY_NUM[ep_num]
    return {
        "episode": e["num"], "title": e["title"], "slug": e["slug"],
        "duration_s": e["duration_s"], "frame_count": e["frame_count"],
        "grade": e["grade"], "music": e["music"],
        "shots": e["shots"], "lines": lines_for(ep_num),
        "cast": CAST, "voices": VOICES,
    }


# ---------------------------------------------------------------------------
# Render presets.  Cycles CPU is the production path (reliable on headless
# runners); EEVEE is available for GPU-equipped local stations.
# ---------------------------------------------------------------------------
RENDER_PRESETS = {
    # name:     width height spp  denoise engine
    "preview":  (540, 960, 4, True, "CYCLES"),
    "draft":    (720, 1280, 8, True, "CYCLES"),
    "standard": (1080, 1920, 16, True, "CYCLES"),
    "final":    (1080, 1920, 32, True, "CYCLES"),
    "4k":       (2160, 3840, 32, True, "CYCLES"),
    "eevee":    (1080, 1920, 16, True, "EEVEE"),
}


def render_plan(preset: str = "final") -> dict:
    w, h, spp, denoise, engine = RENDER_PRESETS[preset]
    return {"width": w, "height": h, "samples": spp, "denoise": denoise,
            "engine": engine, "fps": FPS, "frame_count": EPISODE_FRAMES,
            "duration_seconds": EPISODE_SECONDS, "preset": preset}


def save_json(path, data) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
