"""Atmosphere and practical effects: rain, fog, dust, flicker, lightning,
window droplets, wet sheen, smoke and ghost reflections.

All effects are real scene objects driven by ``FXState.update(t)`` once per
rendered frame - deterministic, resumable, and cheap enough for Cycles CPU.
"""
from __future__ import annotations

import math
import random

import bpy
from mathutils import Vector

import draw
import sets


class FXState:
    def __init__(self):
        self.updaters = []
        self.info = {}

    def update(self, t):
        for fn in self.updaters:
            fn(t)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _streak_material(color="#B9CDE0", strength=0.55, alpha=0.34):
    return sets.mat_emit("rainstreak", color, strength, alpha=alpha)


def _quad(name, loc, w, h, mat, rot=(0, 0, 0)):
    return sets.plane(name, loc, (w, h), mat, rot=rot)


def _billboard_quad(name, loc, w, h, mat):
    return sets.plane(name, loc, (w, h), mat,
                      rot=(math.radians(90), 0, 0))


# ---------------------------------------------------------------------------
# rain
# ---------------------------------------------------------------------------
def rain(scene, env, heavy=False, area=(-7, 7, -7, 4), count=None):
    count = count or (650 if heavy else 320)
    mat = _streak_material(alpha=0.30 if heavy else 0.22)
    drops = []
    rng = random.Random(317 + scene.name.__hash__() % 99991)
    x0, x1, y0, y1 = area
    for i in range(count):
        x = rng.uniform(x0, x1)
        y = rng.uniform(y0, y1)
        z0 = rng.uniform(1.5, 9.0)
        speed = rng.uniform(6.5, 9.5)
        ln = rng.uniform(0.22, 0.55)
        ob = _billboard_quad(f"rain_{i}", (x, y, z0), 0.012, ln, mat)
        ob.rotation_euler = (0, 0, math.radians(rng.uniform(-4, 4)))
        drops.append((ob, x, y, z0, speed, ln, rng.uniform(0, 10)))

    def update(t, drops=drops):
        for ob, x, y, z0, speed, ln, ph in drops:
            z = (z0 - speed * t) % 9.5
            ob.location = (x + math.sin(t * 0.7 + ph) * 0.05, y, z + 0.6)
            ob.rotation_euler[2] = math.radians(-6)
    return update, {"rain_drops": count}


def splashes(scene, env, heavy=False, count=40):
    mat = sets.mat_emit("splash", "#C9DCEC", 1.2, alpha=0.35)
    rings = []
    rng = random.Random(117)
    for i in range(count):
        x = rng.uniform(-4, 4)
        y = rng.uniform(-4, 4)
        ob = bpy.data.meshes.new(f"splash_{i}")
        pts = []
        for k in range(14):
            a = 2 * math.pi * k / 14
            pts.append((math.cos(a) * 0.09, math.sin(a) * 0.09, 0))
        ob.from_pydata(pts, [], [tuple(range(14))])
        ob.update()
        o = bpy.data.objects.new(f"splash_{i}", ob)
        o.location = (x, y, 0.012)
        o.data.materials.append(mat)
        scene.collection.objects.link(o)
        rings.append((o, rng.uniform(0, 1.2), rng.uniform(0.6, 1.0)))

    def update(t):
        for o, phase, spd in rings:
            u = ((t * spd + phase) % 1.0)
            s = 0.25 + u * 1.6
            o.scale = (s, s, s)
            o.hide_render = u > 0.75
    return update, {"splash_rings": count}


# ---------------------------------------------------------------------------
# volumetric-ish fog: soft alpha sheets + drifting banks
# ---------------------------------------------------------------------------
def fog(scene, env, density=0.05, color="#8FA6B8", height=1.2):
    mats = [sets.mat_emit(f"fogm{i}", color, 0.35, alpha=density * (1.0 - i * 0.1))
            for i in range(4)]
    planes = []
    zs = (0.25, 0.6, 1.1, 1.8)
    for i, z in enumerate(zs):
        p = _billboard_quad(f"fog_{i}", (0, 1.5, z), 16, 4.5, mats[i])
        planes.append((p, i))
    ground = _quad("fog_ground", (0, 1.0, 0.28), 18, 6,
                   sets.mat_emit("fogground", color, 0.3, alpha=density * 1.8))

    def update(t):
        for p, i in planes:
            p.location.x = math.sin(t * 0.08 + i * 1.7) * 0.8
        ground.location.x = math.sin(t * 0.05) * 0.5
    return update, {"fog_sheets": len(planes) + 1}


# ---------------------------------------------------------------------------
# dust
# ---------------------------------------------------------------------------
def dust(scene, env, count=90, color="#E8DCC4", strength=2.0, height=2.6):
    mat = sets.mat_emit("dust", color, strength, alpha=0.5)
    rng = random.Random(44)
    motes = []
    for i in range(count):
        x = rng.uniform(-2.8, 2.8)
        y = rng.uniform(-1.0, 3.0)
        z = rng.uniform(0.3, height)
        ob = sets.sphere(f"dust_{i}", (x, y, z), 0.006, mat, segs=6, rings=4)
        motes.append((ob, x, y, z, rng.uniform(0.1, 0.4), rng.uniform(0, 6.28)))

    def update(t):
        for ob, x, y, z, spd, ph in motes:
            ob.location = (x + math.sin(t * 0.25 + ph) * 0.18,
                           y + math.cos(t * 0.19 + ph) * 0.12,
                           z + math.sin(t * 0.31 + ph * 1.7) * 0.10)
    return update, {"dust_motes": count}


# ---------------------------------------------------------------------------
# light flicker
# ---------------------------------------------------------------------------
def flicker(scene, env, lights=None, style="unstable", amp=0.35):
    lights = lights if lights is not None else list(env.get("lights", []))
    bases = [(l, l.data.energy) for l in lights if l.type in ("POINT", "SPOT", "AREA")]
    rng = random.Random(317)

    def update(t):
        for i, (l, base) in enumerate(bases):
            if style == "unstable":
                n = (math.sin(t * 31.0 + i) * 0.35 +
                     math.sin(t * 7.3 + i * 2.1) * 0.4 +
                     (0.25 if math.sin(t * 1.9 + i) > 0.82 else 0.0))
                f = 1.0 - amp * max(0.0, 0.5 + 0.5 * n)
            elif style == "dying":
                f = 0.55 + 0.45 * max(0.0, math.sin(t * 3.1 + i)) ** 6
                if math.sin(t * 18.0 + i * 3) > 0.965:
                    f *= 0.15
            else:  # breathe
                f = 0.85 + 0.15 * math.sin(t * 1.3 + i)
            l.data.energy = base * max(0.04, f)
    return update, {"flicker_lights": len(bases)}


# ---------------------------------------------------------------------------
# lightning
# ---------------------------------------------------------------------------
def lightning(scene, env, cues=(), extra_energy=120.0):
    base_world = None
    if scene.world and scene.world.use_nodes:
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            base_world = bg.inputs[1].default_value
    base_lights = [(l, l.data.energy) for l in env.get("lights", [])
                   if l.type in ("POINT", "AREA", "SPOT")]
    strike = bpy.data.lights.new("lightning_strike", "AREA")
    strike.energy = extra_energy
    strike.color = draw._srgb("#C9DCF5")[:3]
    strike.size = 8.0
    ob = bpy.data.objects.new("lightning_strike", strike)
    ob.location = (0, -8, 9)
    ob.rotation_euler = (math.radians(35), 0, 0)
    scene.collection.objects.link(ob)
    times = [max(0.05, float(t) - 0.30) for _name, t in cues]
    if not times:
        times = (1.4, 3.9)

    def update(t):
        flash = 0.0
        for i, tt in enumerate(times):
            dt = t - tt
            if 0 <= dt < 0.55:
                flash = max(flash, math.exp(-dt * 9.0) *
                            (1.0 if (dt < 0.10 or 0.22 < dt < 0.30) else 0.25))
        ob.data.energy = 8.0 + flash * extra_energy
        if base_world is not None and scene.world and scene.world.use_nodes:
            bg = scene.world.node_tree.nodes.get("Background")
            if bg:
                bg.inputs[1].default_value = base_world * (1.0 + flash * 3.5)
        for l, base in base_lights:
            l.data.energy = base * (1.0 + flash * 0.25)
    return update, {"lightning_strikes": len(times)}


# ---------------------------------------------------------------------------
# wet sheen, window droplets, smoke, ghost reflections
# ---------------------------------------------------------------------------
WINDOW_PLANES = {
    "bedroom_noor": ((1.0, 3.10, 1.65), (1.15, 1.35)),
    "bedroom_sami": ((1.0, 3.10, 1.65), (1.15, 1.35)),
    "foyer": ((2.35, 3.98, 1.55), (0.9, 1.25)),
    "kitchen": ((-2.0, 3.38, 1.7), (1.2, 1.0)),
    "living": ((1.9, 3.20, 1.5), (1.35, 1.35)),
}


def window_droplets(scene, env, count=170):
    key = env.get("key")
    if key not in WINDOW_PLANES:
        return (lambda t: None), {}
    (wx, wy, wz), (ww, wh) = WINDOW_PLANES[key]
    mat = sets.mat_emit("droplet", "#9FB8CE", 0.9, alpha=0.35)
    rng = random.Random(66)
    drops = []
    for i in range(count):
        dx = rng.uniform(-ww / 2, ww / 2)
        dz = rng.uniform(-wh / 2, wh / 2)
        r = rng.uniform(0.004, 0.014)
        ob = sets.sphere(f"drop_{i}", (wx + dx, wy - 0.03, wz + dz), r, mat,
                         scale=(1, 0.25, rng.uniform(1.5, 4.0)),
                         segs=6, rings=4)
        drops.append((ob, dx, dz, rng.uniform(0.01, 0.06), rng.uniform(0, 9)))

    def update(t):
        for ob, dx, dz, spd, ph in drops:
            wy2 = (dz - (t * spd + ph) % (wh + 0.2)) + wh / 2
            ob.location = (wx + dx, wy - 0.03, wz - wh / 2 + wy2)
    return update, {"window_droplets": count}


def wet_sheen(scene, env):
    key = env.get("key", "")
    floor_y = {"foyer": 1.2, "hallway": 2.0, "kitchen": 1.5,
               "bedroom_noor": 1.9, "bedroom_sami": 1.9}.get(key, 1.0)
    mat = sets.mat("sheen", "#1C2224", rough=0.05, metal=0.55, alpha=0.28,
                   transmission=0.2)
    p = sets.plane("wet_sheen", (0, floor_y, 0.006), (3.2, 2.6), mat)
    p.hide_render = False
    return (lambda t: None), {"wet_sheen": 1}


def smoke(scene, env, count=16, origin=(1.3, 2.0, 0.05), color="#9AA6A4"):
    mat = sets.mat_emit("smoke", color, 0.4, alpha=0.10)
    rng = random.Random(9)
    puffs = []
    for i in range(count):
        ob = _billboard_quad(f"smoke_{i}", (origin[0], origin[1], origin[2]),
                             1.2, 1.2, mat)
        puffs.append((ob, rng.uniform(0, 5), rng.uniform(0.3, 0.7),
                      rng.uniform(0, 6.28)))

    def update(t):
        for ob, ph, spd, ang in puffs:
            u = ((t * spd + ph) % 5.0) / 5.0
            ob.location = (origin[0] + math.sin(ang + u * 3) * 0.25,
                           origin[1], origin[2] + u * 2.2)
            s = 0.5 + u * 1.6
            ob.scale = (s, s, s)
            ob.rotation_euler = (math.radians(90), 0,
                                 math.radians(ang * 10 + u * 20))
    return update, {"smoke_puffs": count}


def ghost(scene, env, who="lily", at=(1.0, 3.0, 0.0), height=1.24,
          alpha=0.30):
    """A pale, semi-transparent figure used for reflections / presences."""
    mat = sets.mat_emit("ghost", "#CBD8DC", 0.8, alpha=alpha)
    root = bpy.data.objects.new("ghost_root", None)
    root.location = at
    scene.collection.objects.link(root)
    H = height
    head = sets.sphere("ghost_head", (0, 0, H * 0.88), H * 0.085, mat,
                       scale=(1.0, 0.55, 1.15), segs=14, rings=8)
    body_pts = [(-H * 0.13, 0.0, H * 0.30), (H * 0.13, 0.0, H * 0.30),
                (H * 0.10, 0.0, H * 0.75), (-H * 0.10, 0.0, H * 0.75)]
    me = bpy.data.meshes.new("ghost_body")
    me.from_pydata([(x, y, z) for x, y, z in body_pts], [], [(0, 1, 2, 3)])
    me.update()
    body = bpy.data.objects.new("ghost_body", me)
    body.location = at
    body.data.materials.append(mat)
    scene.collection.objects.link(body)
    head.parent = root
    body.parent = root
    hair = sets.sphere("ghost_hair", (0, 0.01, H * 0.86), H * 0.10, mat,
                       scale=(1.05, 0.5, 1.35), segs=14, rings=8)
    hair.parent = root
    head.location = (0, 0, H * 0.88)
    hair.location = (0, 0.01, H * 0.86)

    def update(t):
        root.location.z = math.sin(t * 0.5) * 0.01
    return update, {"ghost": 1}


# ---------------------------------------------------------------------------
# build all effects for a shot
# ---------------------------------------------------------------------------
def build(scene, shot, env):
    st = FXState()
    fx = set(shot.get("fx", []))
    cues = [c for c in shot.get("sfx", []) if "thunder" in c[0]]
    exterior = env.get("key") in ("ext_house", "garden")
    if "heavy_rain" in fx:
        if exterior:
            for fn in (rain(scene, env, heavy=True),
                       splashes(scene, env, heavy=True)):
                st.updaters.append(fn[0])
                st.info.update(fn[1])
        else:
            st.updaters.append(window_droplets(scene, env)[0])
    elif "rain" in fx:
        if exterior:
            for fn in (rain(scene, env), splashes(scene, env)):
                st.updaters.append(fn[0])
                st.info.update(fn[1])
        else:
            st.updaters.append(window_droplets(scene, env)[0])
    if "fog" in fx:
        fn, info = fog(scene, env, density=0.055 if exterior else 0.035)
        st.updaters.append(fn)
        st.info.update(info)
    if "dust" in fx:
        fn, info = dust(scene, env)
        st.updaters.append(fn)
        st.info.update(info)
    if "flicker" in fx:
        fn, info = flicker(scene, env, style="unstable")
        st.updaters.append(fn)
        st.info.update(info)
    if "lightning" in fx:
        fn, info = lightning(scene, env, cues=cues)
        st.updaters.append(fn)
        st.info.update(info)
    if "wet" in fx:
        fn, info = wet_sheen(scene, env)
        st.updaters.append(fn)
        st.info.update(info)
    if "smoke" in fx:
        fn, info = smoke(scene, env)
        st.updaters.append(fn)
        st.info.update(info)
    if "dawn_light" in fx:
        # bonus sunrise key through the porch side
        sets.light_area("dawn_key", (-4, -2, 3.0), (0, 2.0, 1.0), 260,
                        "#FFCFA0", size=3.0)
        sets.world(scene, "#2A2A30", 0.85)
    return st
