"""Virtual cinema camera system.

Every shot gets a *designed* move, never a random one.  Presets are parametric
functions of shot progress ``u`` in [0, 1] that return camera position, aim
point, focal length, f-stop and focus distance.  ``rig.update(u)`` writes the
transform, so animation is frame-exact without depending on f-curves.

Presets
-------
establish  wide, high-ish, gentle push-in            medium   eye-level 50mm
close      chest/face framing 85mm                    ecu      100mm macro
low        floor-level horror angle                   high     looking down
ots        over-the-shoulder                          track    lateral dolly
push       dolly + focus pull                         pull     reveal
crane      descend from above                         handheld controlled drift
pov        first person                               tilt     floor-to-face
orbit      30-degree arc                              follow   behind subject
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector, Quaternion

import config

LENSES = {"wide": 24, "normal": 35, "medium": 50, "long": 85, "macro": 100}


def ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def ease_in(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * u


def _lerp(a, b, t):
    return a + (b - a) * t


def _noise(t: float, seed: float = 0.0):
    """Deterministic layered sine 'handheld' signal in [-1, 1]."""
    return (math.sin(t * 5.31 + seed) * 0.55 +
            math.sin(t * 8.17 + seed * 2.3) * 0.28 +
            math.sin(t * 13.7 + seed * 0.7) * 0.17)


class CameraRig:
    def __init__(self, scene, env, shot, cast_info, chars):
        self.scene = scene
        self.env = env
        self.shot = shot
        self.cast_info = cast_info      # list of dicts with world pos + height
        self.chars = chars
        self.opts = shot.get("cam_opts", {}) or {}
        self.dur = shot["frames"] / float(config.FPS)
        self.preset = shot["cam"]
        mark = env["marks"].get(shot["target"], (0.0, 0.0))
        self.mark = Vector((mark[0], mark[1], 0.0))
        self.head_z = 1.30
        for ci in cast_info:
            if abs(ci["pos"][0] - self.mark.x) < 1.9 and abs(ci["pos"][1] - self.mark.y) < 2.4:
                self.head_z = max(self.head_z, ci["height"] * 0.92)
        # explicit aim point (clock, bulb, hatch, window...) wins
        aim = self.opts.get("aim")
        if aim:
            self.aim = Vector(aim)
        else:
            self.aim = Vector((self.mark.x, self.mark.y,
                               self.opts.get("aim_z", self.head_z)))
        self.lens = float(self.opts.get("lens", 50.0))
        self.fstop = float(self.opts.get("fstop", 2.8))
        self.seed = float(sum(ord(ch) for ch in shot["id"])) * 0.37
        self.shake = float(self.opts.get("shake", 0.0))
        self.focus_start = self.opts.get("focus_start")
        self.focus_end = self.opts.get("focus_end")
        self._cam = self._make_camera()

    # ------------------------------------------------------------------
    def _make_camera(self):
        data = bpy.data.cameras.new(f"Cam_{self.shot['id']}")
        data.lens = self.lens
        data.sensor_fit = "VERTICAL"
        data.sensor_height = 24.0
        data.clip_start = 0.04
        data.clip_end = 150.0
        data.dof.use_dof = True
        data.dof.aperture_fstop = self.fstop
        data.dof.aperture_blades = 7
        data.dof.aperture_rotation = math.radians(12)
        cam = bpy.data.objects.new(f"Cam_{self.shot['id']}", data)
        self.scene.collection.objects.link(cam)
        cam.rotation_mode = "QUATERNION"
        self.scene.camera = cam
        return cam

    # ------------------------------------------------------------------
    def _default_eye(self):
        c = self.env.get("camera", (0.0, -3.0, 1.55))
        return Vector(c)

    def _mark_offset(self, back=2.0, side=0.6, height=1.55):
        # camera sits mostly on the -Y side of the mark, slightly off-axis
        return Vector((self.mark.x + side, self.mark.y - back, height))

    def _params(self, u: float):
        """Return (pos, aim, lens, fstop, focus_distance_override|None)."""
        e = ease(u)
        pres = self.preset
        pos = self._default_eye()
        aim = self.aim.copy()
        lens = self.lens
        fstop = self.fstop
        focus = None
        over = self.opts.get("over")
        back = float(self.opts.get("back", 2.0))
        side = float(self.opts.get("side", 0.55))
        height = float(self.opts.get("height", 1.55))
        push = float(self.opts.get("push", 0.9))

        if pres == "establish":
            start = self._mark_offset(back + push, side + 0.8, height + 0.55)
            end = self._mark_offset(back, side + 0.15, height + 0.1)
            pos = start.lerp(end, e)
            lens = self.opts.get("lens", 24)
            fstop = self.opts.get("fstop", 5.6)
            aim.z = max(0.8, aim.z * 0.9)
        elif pres == "medium":
            pos = self._mark_offset(back, side, height)
            lens = self.opts.get("lens", 50)
        elif pres == "close":
            pos = self._mark_offset(back * 0.62, side * 0.5, height + 0.05)
            lens = self.opts.get("lens", 85)
            fstop = self.opts.get("fstop", 2.2)
        elif pres == "ecu":
            pos = self._mark_offset(back * 0.36, side * 0.28, height + 0.05)
            lens = self.opts.get("lens", 100)
            fstop = self.opts.get("fstop", 1.8)
        elif pres == "low":
            pos = Vector((self.mark.x + side, self.mark.y - back, 0.30))
            aim.z = aim.z + 0.15
            lens = self.opts.get("lens", 28)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "high":
            pos = Vector((self.mark.x + side + 0.5, self.mark.y - back,
                          height + 1.4))
            lens = self.opts.get("lens", 35)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "ots":
            # stand behind the first cast member, looking past their shoulder
            if over is None and self.cast_info:
                over = self.cast_info[0]["who"]
            base = None
            for ci in self.cast_info:
                if ci["who"] == over:
                    base = Vector((ci["pos"][0], ci["pos"][1], 0.0))
            if base is None:
                base = self.mark
            pos = Vector((base.x + 0.55, base.y - 1.15, 1.62))
            aim = Vector((self.aim.x, self.aim.y, max(1.0, aim.z * 0.92)))
            lens = self.opts.get("lens", 45)
            fstop = self.opts.get("fstop", 2.4)
        elif pres == "track":
            d = float(self.opts.get("dir", 1.0))
            span = float(self.opts.get("span", 1.7))
            cx = self.mark.x + d * ((-0.5 + e) * span)
            pos = Vector((cx + side, self.mark.y - back, height))
            lens = self.opts.get("lens", 45)
            fstop = self.opts.get("fstop", 2.8)
        elif pres == "push":
            start = self._mark_offset(back, side, height)
            end = self._mark_offset(back * 0.45, side * 0.6, height + 0.08)
            pos = start.lerp(end, e)
            lens = _lerp(self.opts.get("lens", 40), self.opts.get("lens_end", 60), e)
            fstop = self.opts.get("fstop", 2.2)
            if self.focus_start:
                focus = _lerp(self.focus_start, self.focus_end or
                              (pos - aim).length, e)
        elif pres == "pull":
            start = self._mark_offset(back * 0.5, side * 0.5, height)
            end = self._mark_offset(back + push, side + 0.9, height + 0.5)
            pos = start.lerp(end, e)
            lens = _lerp(self.opts.get("lens", 60), self.opts.get("lens_end", 30), e)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "crane":
            start = Vector((self.mark.x + side, self.mark.y - back,
                            height + 1.9))
            end = Vector((self.mark.x + side * 0.7, self.mark.y - back * 0.85,
                          height))
            pos = start.lerp(end, e)
            lens = self.opts.get("lens", 35)
            fstop = self.opts.get("fstop", 3.2)
        elif pres == "handheld":
            pos = self._mark_offset(back, side, height)
            amp = float(self.opts.get("shake", 0.035))
            t = u * self.dur
            pos.x += _noise(t * 0.9, self.seed) * amp
            pos.z += _noise(t * 0.75, self.seed + 2.1) * amp * 0.7
            pos.y += _noise(t * 0.5, self.seed + 4.2) * amp * 0.4
            aim.x += _noise(t * 0.6, self.seed + 7.0) * amp * 1.6
            aim.z += _noise(t * 0.7, self.seed + 9.0) * amp * 1.2
            lens = self.opts.get("lens", 45)
            fstop = self.opts.get("fstop", 2.4)
        elif pres == "pov":
            # eye of the character standing on the target mark, looking at "at"
            eye = self.opts.get("eye")
            if eye:
                pos = Vector(eye)
            else:
                pos = Vector((self.mark.x, self.mark.y, 1.55))
            at = self.opts.get("at")
            if at:
                aim = Vector(at)
            lens = self.opts.get("lens", 26)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "tilt":
            pos = self._mark_offset(back, side, 0.55)
            start_aim = Vector((aim.x, aim.y, 0.25))
            aim = start_aim.lerp(Vector((aim.x, aim.y, aim.z)), e)
            lens = self.opts.get("lens", 35)
            fstop = self.opts.get("fstop", 3.5)
        elif pres == "orbit":
            ang = math.radians(_lerp(-20.0, 20.0, e))
            rad = float(self.opts.get("radius", back))
            pos = Vector((self.mark.x + math.sin(ang) * rad,
                          self.mark.y - math.cos(ang) * rad, height))
            lens = self.opts.get("lens", 50)
            fstop = self.opts.get("fstop", 2.6)
        elif pres == "follow":
            # behind the subject, matching their forward motion
            ci = self.cast_info[0] if self.cast_info else None
            if ci:
                p = ci["world_pos"] if "world_pos" in ci else Vector(
                    (ci["pos"][0], ci["pos"][1], 0.0))
                pos = Vector((p.x + 0.35, p.y - 1.75, 1.55))
                aim = Vector((p.x, p.y + 0.6, ci["height"] * 0.8))
            lens = self.opts.get("lens", 32)
            fstop = self.opts.get("fstop", 3.0)

        if self.shake and pres not in ("handheld",):
            t = u * self.dur
            pos.x += _noise(t, self.seed) * self.shake
            pos.z += _noise(t * 0.8, self.seed + 3.0) * self.shake * 0.6
        return pos, aim, lens, fstop, focus

    # ------------------------------------------------------------------
    def update(self, local_frame: int, world_positions=None):
        u = local_frame / max(1, self.shot["frames"] - 1)
        if world_positions:
            for ci in self.cast_info:
                if ci["who"] in world_positions:
                    ci["world_pos"] = world_positions[ci["who"]]
                    ci["pos"] = (ci["world_pos"].x, ci["world_pos"].y)
        pos, aim, lens, fstop, focus = self._params(u)
        cam = self._cam
        cam.location = pos
        direction = aim - pos
        if direction.length < 1e-4:
            direction = Vector((0, 1, 0))
        cam.rotation_quaternion = direction.to_track_quat("-Z", "Y")
        data = cam.data
        data.lens = float(lens)
        data.dof.aperture_fstop = float(fstop)
        dist = focus if focus is not None else direction.length
        data.dof.focus_distance = max(0.25, float(dist))
        # tiny roll for unease in handheld shots
        if self.preset == "handheld":
            roll = math.radians(_noise(u * self.dur * 0.6, self.seed + 11) * 0.55)
            cam.rotation_quaternion = cam.rotation_quaternion @ Quaternion(
                (0, 0, 1), roll)
        return pos, aim


def setup(scene, env, shot, cast_info, chars):
    return CameraRig(scene, env, shot, cast_info, chars)
