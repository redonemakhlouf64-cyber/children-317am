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

# Default aim height for prop targets (metres above the floor).  Without this
# every prop shot aimed at a standing person's chest height and missed tables,
# drains, plates and windows.
TARGET_Z = {
    "table": 0.86, "counter": 0.98, "door": 1.20, "backdoor": 1.20,
    "mirror": 1.55, "window": 1.60, "window_up": 4.95, "porch": 1.00,
    "lawn": 0.35, "drain": 0.12, "shelf": 1.15, "boxes": 0.95,
    "hatch": 1.45, "sofa": 0.85, "bulb": 2.35, "desk": 0.85,
    "floor": 0.45, "center": 1.25, "stairs": 1.60, "top": 3.40,
    "bed": 0.90, "chair": 0.95, "water": 0.25, "clock": 2.25,
    "end": 1.50, "far": 1.25, "street": 3.00, "path": 0.8,
    "gate": 1.2, "tree": 2.2, "hedge": 1.0, "eave": 0.9, "door_left": 1.3,
    "door_right": 1.3, "tv": 0.9, "closet": 1.0, "sink": 0.95,
    "fridge": 1.2, "doorway": 1.3, "stairfoot": 1.2, "hallmouth": 1.2,
    "westwall": 1.3, "window_up": 4.95,
}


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
            dz = self.opts.get("aim_z")
            if dz is None:
                dz = TARGET_Z.get(shot["target"], self.head_z)
            self.aim = Vector((self.mark.x, self.mark.y, dz))
        self.explicit_aim = bool(aim)
        self.dynamic_aim = (not self.explicit_aim and
                            self.preset not in ("establish", "ots", "follow",
                                                "pov"))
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

        # Explicit camera placement wins over every preset formula.  Used for
        # side-wall targets (mirrors, windows), POV shots and wide exteriors.
        if "from" in self.opts:
            a = Vector(self.opts["from"])
            b = Vector(self.opts.get("to", self.opts["from"]))
            pos = a.lerp(b, e)
            lens = float(self.opts.get("lens", self.lens))
            fstop = float(self.opts.get("fstop", self.fstop))
            if self.focus_start:
                focus = _lerp(self.focus_start, self.focus_end or
                              (pos - aim).length, e)
            return pos, aim, lens, fstop, focus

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
            fstop = self.opts.get("fstop", 2.8)
        elif pres == "close":
            pos = self._mark_offset(back * 0.72, side * 0.5, height + 0.05)
            lens = self.opts.get("lens", 65)
            fstop = self.opts.get("fstop", 2.2)
        elif pres == "ecu":
            pos = self._mark_offset(back * 0.50, side * 0.28, height + 0.05)
            lens = self.opts.get("lens", 85)
            fstop = self.opts.get("fstop", 1.8)
        elif pres == "low":
            pos = Vector((self.mark.x + side, self.mark.y - back, 0.30))
            aim.z = aim.z + 0.15
            lens = self.opts.get("lens", 28)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "high":
            # stay below the 2.7-2.9 m ceilings of every interior set
            pos = Vector((self.mark.x + side + 0.5, self.mark.y - back,
                          min(height + 1.05, 2.44)))
            lens = self.opts.get("lens", 35)
            fstop = self.opts.get("fstop", 4.0)
        elif pres == "ots":
            # stand close behind the first cast member, looking past their
            # shoulder; a wide lens keeps the foreground shoulder in frame
            # while the target stays readable
            if over is None and self.cast_info:
                over = self.cast_info[0]["who"]
            base = None
            for ci in self.cast_info:
                if ci["who"] == over:
                    base = Vector((ci["pos"][0], ci["pos"][1], 0.0))
            if base is None:
                base = self.mark
            pos = Vector((base.x + 0.42, base.y - 1.20, 1.58))
            aim = Vector((self.aim.x, self.aim.y, max(1.05, aim.z)))
            lens = self.opts.get("lens", 32)
            fstop = self.opts.get("fstop", 2.8)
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
    # Geometry the camera is allowed to pass through / see through.  2D cast
    # planes, rain, fog, glass, windows, mirrors and floor coverings must
    # never pull the camera.
    _SKIP_OCCL = ("ghost", "rain", "fog", "dust", "splash", "lightning",
                  "shadow", "glass", "water", "win", "stain", "mirror", "rug",
                  "runner", "curtain", "photo", "drop", "contact")

    def _blocked_distance(self, pos, aim):
        """Distance from aim to the first solid set piece before ``pos``."""
        d = pos - aim
        dist = d.length
        if dist < 1e-4:
            return None
        try:
            deps = bpy.context.evaluated_depsgraph_get()
        except Exception:
            return None
        direction = d / dist
        origin = aim + direction * 0.04
        travel = 0.0
        for _ in range(10):
            remaining = dist - travel
            if remaining < 0.08:
                return None
            try:
                hit, loc, _nor, _idx, obj, _mat = self.scene.ray_cast(
                    deps, origin, direction, distance=remaining)
            except Exception:
                return None
            if not hit or obj is None:
                return None
            if obj.get("cast2d") or obj.get("fx_only"):
                step = (loc - origin).length + 0.03
                origin = loc + direction * 0.03
                travel += step
                continue
            nm = (obj.name or "").lower()
            if any(tok in nm for tok in self._SKIP_OCCL):
                step = (loc - origin).length + 0.03
                origin = loc + direction * 0.03
                travel += step
                continue
            return (loc - aim).length
        return None

    def _avoid_occlusion(self, pos, aim):
        """Never let a wall, shelf or stair slab sit between lens and subject.

        Cameras are authored as offsets from a mark; when a set piece blocks
        that offset the rig slides forward along the aim ray until the lens
        sits just in front of the obstruction, keeping the intended framing.
        """
        if self.opts.get("noclip"):
            return pos
        hit_d = self._blocked_distance(pos, aim)
        if hit_d is None:
            return pos
        full = (pos - aim).length
        # Only rescue a lens that is actually buried in a wall / slab / crate.
        # An obstruction further than ~0.55 m in front of the camera is
        # foreground set dressing, not a camera collision: pulling in for it
        # would shove the lens past the actors.
        if full < 1.0 or hit_d > full - 0.55:
            return pos
        direction = (pos - aim) / full
        return aim + direction * max(0.55, hit_d - 0.22)

    # ------------------------------------------------------------------
    def _track_cast_heads(self):
        """Aim at the real animated eye-line of the cast on the target mark.

        Sitting, kneeling and hiding characters drop a long way below the
        standing height; a fixed aim height points the lens over their heads.
        """
        close, wide = [], []
        for ci, ch in zip(self.cast_info, self.chars):
            x = ch["root"].location.x
            y = ch["root"].location.y
            dx, dy = abs(x - self.aim.x), abs(y - self.aim.y)
            if dx > 1.6 or dy > 1.6:
                continue
            scale = ch["root"].scale.z
            z = (ch["root"].location.z +
                 scale * (ch["hips"].location.y + ch["head"].location.y))
            wide.append(z)
            if dx < 0.85 and dy < 0.95:
                close.append(z)
        zs = close or wide
        if not zs:
            return
        zs.sort()
        # High/crane lenses look down at the group; centring on the eyes
        # crops the seated bodies at the frame bottom, so aim lower.
        drop = {"high": 0.34, "crane": 0.24}.get(self.preset, 0.0)
        self.aim.z = zs[len(zs) // 2] + 0.02 - drop

    def update(self, local_frame: int, world_positions=None):
        u = local_frame / max(1, self.shot["frames"] - 1)
        if world_positions:
            for ci in self.cast_info:
                if ci["who"] in world_positions:
                    ci["world_pos"] = world_positions[ci["who"]]
                    ci["pos"] = (ci["world_pos"].x, ci["world_pos"].y)
        if self.dynamic_aim:
            self._track_cast_heads()
        pos, aim, lens, fstop, focus = self._params(u)
        # Occlusion rescue is opt-in per shot; the heuristic misfired on
        # close two-shots and pulled lenses through tabletop groupings.
        if self.opts.get("rescue"):
            pos = self._avoid_occlusion(pos, aim)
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
