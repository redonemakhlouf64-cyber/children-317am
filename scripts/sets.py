"""Reusable 3D sets for "The Children at 3:17 AM".

Every environment is real geometry (metres, floor at z = 0) with Principled
materials, practical lights and atmosphere.  Sets are built deterministically
from the same parameter tables each time, so 17 Alder Lane looks identical in
all eight episodes.

Conventions
-----------
* Interior rooms: 6-7 m wide (X), 8-9 m deep (Y), 2.75 m high.
* The camera lives on the -Y side and looks toward +Y.
* ``build(key, scene, mood)`` returns a dict with ``marks`` (standing points),
  ``camera`` (default camera point), ``target`` and the list of practical
  lights (handed to fx.py for flicker).
"""
from __future__ import annotations

import math

import bpy
from mathutils import Vector

import draw

_SCENE = None
_LIGHTS = []
_T = 0.0  # global "dressing" jitter, deterministic


def begin(scene):
    global _SCENE, _LIGHTS
    _SCENE = scene
    _LIGHTS = []


def reset():
    """Drop cached material wrappers after a Blender factory reset."""
    global _SCENE, _LIGHTS
    _MATS.clear()
    _SCENE = None
    _LIGHTS = []


def link(obj):
    _SCENE.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------------------
# materials
# ---------------------------------------------------------------------------
_MATS = {}


def _set(node, key, value):
    if key in node.inputs:
        node.inputs[key].default_value = value


def mat(name, color, rough=0.75, metal=0.0, emit=0.0, emit_color=None,
        alpha=1.0, bump=0.0, noise_scale=9.0, variation=None, var_scale=3.5,
        transmission=0.0, ior=1.45):
    key = (name, color, rough, metal, emit, emit_color, alpha, bump,
           noise_scale, variation, var_scale, transmission, ior)
    if key in _MATS and _MATS[key].name in bpy.data.materials:
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    _set(bsdf, "Base Color", draw._srgb(color))
    _set(bsdf, "Roughness", rough)
    _set(bsdf, "Metallic", metal)
    _set(bsdf, "IOR", ior)
    _set(bsdf, "Transmission Weight", transmission)
    _set(bsdf, "Specular IOR Level", 0.35)
    if alpha < 0.999:
        _set(bsdf, "Alpha", alpha)
        try:
            m.blend_method = "BLEND"
        except Exception:
            pass
        try:
            m.surface_render_method = "DITHERED"
        except Exception:
            pass
    if emit > 0:
        _set(bsdf, "Emission Color", draw._srgb(emit_color or color))
        _set(bsdf, "Emission Strength", emit)
    if variation:
        noise = nt.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = var_scale
        noise.inputs["Detail"].default_value = 4.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = draw._srgb(color)
        ramp.color_ramp.elements[1].color = draw._srgb(variation)
        ramp.color_ramp.elements[0].position = 0.25
        ramp.color_ramp.elements[1].position = 0.75
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    if bump > 0:
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 6.0
        bmp = nt.nodes.new("ShaderNodeBump")
        bmp.inputs["Strength"].default_value = bump
        bmp.inputs["Distance"].default_value = 0.02
        nt.links.new(tex.outputs["Fac"], bmp.inputs["Height"])
        nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    m.use_backface_culling = False
    _MATS[key] = m
    return m


def mat_wood(name, c1="#4A3527", c2="#33241A", rough=0.55):
    key = ("wood", name, c1, c2, rough)
    if key in _MATS and _MATS[key].name in bpy.data.materials:
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"
    wave.inputs["Scale"].default_value = 2.4
    wave.inputs["Distortion"].default_value = 7.0
    wave.inputs["Detail"].default_value = 3.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = draw._srgb(c1)
    ramp.color_ramp.elements[1].color = draw._srgb(c2)
    nt.links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    _set(bsdf, "Roughness", rough)
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = 0.22
    bmp.inputs["Distance"].default_value = 0.01
    nt.links.new(wave.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    _MATS[key] = m
    return m


def mat_emit(name, color, strength=4.0, alpha=1.0):
    key = ("emit", name, color, strength, alpha)
    if key in _MATS and _MATS[key].name in bpy.data.materials:
        return _MATS[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = draw._srgb(color)
    em.inputs["Strength"].default_value = strength
    if alpha < 0.999:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
        m.blend_method = "BLEND"
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    _MATS[key] = m
    return m


def mat_glass(name="glass", tint="#0C1520", rough=0.06):
    return mat(name, tint, rough=rough, metal=0.65, alpha=0.55,
               transmission=0.35, ior=1.45)


# ---------------------------------------------------------------------------
# geometry primitives
# ---------------------------------------------------------------------------
def box(name, loc, size, material, bevel=0.012, rot_z=0.0, rot_x=0.0,
        rot_y=0.0, parent=None):
    me = bpy.data.meshes.new(name)
    sx, sy, sz = size[0] / 2, size[1] / 2, size[2] / 2
    verts = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
             (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    faces = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2),
             (2, 6, 7, 3), (3, 7, 4, 0)]
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = (rot_x, rot_y, rot_z)
    ob.data.materials.append(material)
    if bevel > 0:
        mod = ob.modifiers.new("bevel", "BEVEL")
        mod.width = bevel
        mod.segments = 2
        mod.limit_method = "ANGLE"
    link(ob)
    if parent:
        ob.parent = parent
    return ob


def plane(name, loc, size, material, rot=(0, 0, 0), parent=None):
    me = bpy.data.meshes.new(name)
    sx, sy = size[0] / 2, size[1] / 2
    me.from_pydata([(-sx, -sy, 0), (sx, -sy, 0), (sx, sy, 0), (-sx, sy, 0)],
                   [], [(0, 1, 2, 3)])
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(material)
    link(ob)
    if parent:
        ob.parent = parent
    return ob


def cylinder(name, loc, radius, depth, material, rot=(0, 0, 0), verts=24,
             parent=None):
    """Cylinder built from mesh data (no bpy.ops, safe in background mode)."""
    me = bpy.data.meshes.new(name)
    ring = []
    for i in range(verts):
        a = 2 * math.pi * i / verts
        ring.append((math.cos(a) * radius, math.sin(a) * radius))
    v = [(x, y, -depth / 2) for x, y in ring] + [
        (x, y, depth / 2) for x, y in ring]
    faces = [tuple(range(verts - 1, -1, -1)), tuple(range(verts, verts * 2))]
    for i in range(verts):
        j = (i + 1) % verts
        faces.append((i, j, verts + j, verts + i))
    me.from_pydata(v, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.rotation_euler = rot
    ob.data.materials.append(material)
    link(ob)
    if parent:
        ob.parent = parent
    return ob


def sphere(name, loc, radius, material, scale=(1, 1, 1), segs=16, rings=10,
           parent=None):
    me = bpy.data.meshes.new(name)
    verts, faces = [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        for c in range(segs):
            th = 2 * math.pi * c / segs
            verts.append((math.sin(phi) * math.cos(th) * radius,
                          math.sin(phi) * math.sin(th) * radius,
                          math.cos(phi) * radius))
    for r in range(rings):
        for c in range(segs):
            a = r * segs + c
            b = r * segs + (c + 1) % segs
            faces.append((a, b, b + segs, a + segs))
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    ob.scale = scale
    ob.data.materials.append(material)
    link(ob)
    if parent:
        ob.parent = parent
    return ob


def light_area(name, loc, target, energy, color, size=1.0, shape="SQUARE"):
    d = bpy.data.lights.new(name, "AREA")
    d.energy = energy
    d.color = draw._srgb(color)[:3]
    d.shape = shape
    d.size = size
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    link(ob)
    _aim(ob, target)
    _LIGHTS.append(ob)
    return ob


def light_point(name, loc, energy, color, radius=0.15):
    d = bpy.data.lights.new(name, "POINT")
    d.energy = energy
    d.color = draw._srgb(color)[:3]
    d.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    link(ob)
    _LIGHTS.append(ob)
    return ob


def light_spot(name, loc, target, energy, color, angle=0.6, size=0.2):
    d = bpy.data.lights.new(name, "SPOT")
    d.energy = energy
    d.color = draw._srgb(color)[:3]
    d.spot_size = angle
    d.spot_blend = 0.4
    d.shadow_soft_size = size
    ob = bpy.data.objects.new(name, d)
    ob.location = loc
    link(ob)
    _aim(ob, target)
    _LIGHTS.append(ob)
    return ob


def _aim(ob, target):
    t = tuple(target)
    if len(t) == 2:
        t = (t[0], t[1], 0.0)
    d = Vector(t) - Vector(ob.location)
    if d.length < 1e-6:
        d = Vector((0.0, 0.0, -1.0))
    ob.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def world(scene, color="#070B14", strength=0.35):
    w = bpy.data.worlds.new("SetWorld")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = draw._srgb(color)
        bg.inputs[1].default_value = strength
    scene.world = w
    return w


# ---------------------------------------------------------------------------
# reusable architectural elements
# ---------------------------------------------------------------------------
def floor_boards(name, w, d, material, y=0.0, plank=0.18):
    plane(name, (0, y, 0), (w, d), material)
    # seams catch the light and sell the scale
    seam = mat("seam", "#1B130E", rough=0.9, bump=0.1)
    n = int(d / plank)
    for i in range(n + 1):
        yy = y - d / 2 + i * plank
        box(f"{name}_seam_{i}", (0, yy, 0.002), (w, 0.006, 0.002), seam,
            bevel=0)


def wall(name, x, y, w, h, rot_z, material, thickness=0.12, door=None,
         window=None):
    """A wall slab, optionally pierced by a door or a window."""
    if not door and not window:
        return box(name, (x, y, h / 2), (w, thickness, h), material, bevel=0.01,
                   rot_z=rot_z)
    out = []
    if door:
        dw, dh, dx = door
        side = (w - dw) / 2
        # left / right piers + lintel
        for i, (off, ww) in enumerate([(-(dw / 2 + side / 2), side),
                                       (dw / 2 + side / 2, side)]):
            cx = x + math.cos(rot_z) * (dx + off)
            cy = y + math.sin(rot_z) * (dx + off)
            out.append(box(f"{name}_pier{i}", (cx, cy, h / 2),
                           (ww, thickness, h), material, bevel=0.01,
                           rot_z=rot_z))
        out.append(box(f"{name}_lintel", (x + math.cos(rot_z) * dx,
                                          y + math.sin(rot_z) * dx,
                                          dh + (h - dh) / 2),
                       (dw, thickness, h - dh), material, bevel=0.01,
                       rot_z=rot_z))
    if window:
        ww, wh, wz, wx = window
        side = (w - ww) / 2
        for i, off in enumerate([-(ww / 2 + side / 2), (ww / 2 + side / 2)]):
            cx = x + math.cos(rot_z) * (wx + off)
            cy = y + math.sin(rot_z) * (wx + off)
            out.append(box(f"{name}_wp{i}", (cx, cy, h / 2),
                           (side, thickness, h), material, bevel=0.01,
                           rot_z=rot_z))
        bottom = wz - wh / 2
        out.append(box(f"{name}_wlow", (x + math.cos(rot_z) * wx,
                                        y + math.sin(rot_z) * wx, bottom / 2),
                       (ww, thickness, bottom), material, bevel=0.01,
                       rot_z=rot_z))
        top_h = h - (wz + wh / 2)
        out.append(box(f"{name}_whigh", (x + math.cos(rot_z) * wx,
                                         y + math.sin(rot_z) * wx,
                                         wz + wh / 2 + top_h / 2),
                       (ww, thickness, top_h), material, bevel=0.01,
                       rot_z=rot_z))
    return out


def baseboard(name, x, y, w, rot_z, material, h=0.11):
    return box(name, (x, y, h / 2), (w, 0.03, h), material, bevel=0.004,
               rot_z=rot_z)


def door(name, x, y, rot_z, material, frame_mat, w=0.96, h=2.1, open_deg=0.0):
    """Doorframe + panelled door leaf, hinged on its left edge."""
    t = 0.06
    frame = box(f"{name}_frame", (x, y, h / 2 + 0.02), (w + 0.16, 0.10, h + 0.10),
                frame_mat, bevel=0.01, rot_z=rot_z)
    # carve the look of a frame with four slim bars in front
    for i, (dx, dz, sx, sz) in enumerate([(-w / 2, h / 2, 0.07, h),
                                          (w / 2, h / 2, 0.07, h),
                                          (0, h, w, 0.07)]):
        box(f"{name}_casing{i}", (x + math.cos(rot_z) * dx,
                                  y + math.sin(rot_z) * dx - 0.055, dz),
            (sx, 0.04, sz), frame_mat, bevel=0.006, rot_z=rot_z)
    hinge = bpy.data.objects.new(f"{name}_hinge", None)
    hinge.location = (x - math.cos(rot_z) * w / 2,
                      y - math.sin(rot_z) * w / 2 - 0.02, 0)
    hinge.rotation_euler = (0, 0, rot_z + math.radians(open_deg))
    link(hinge)
    leaf = box(f"{name}_leaf", (w / 2, 0, h / 2), (w, t, h), material,
               bevel=0.008)
    leaf.parent = hinge
    leaf.location = (w / 2, 0, h / 2)
    for i, (pz, ph) in enumerate([(h * 0.72, 0.55), (h * 0.34, 0.7)]):
        box(f"{name}_panel{i}", (w / 2, -0.035, pz), (w * 0.62, 0.012, ph),
            frame_mat, bevel=0.006, parent=hinge)
    cylinder(f"{name}_knob", (w * 0.86, -0.06, 1.02), 0.028, 0.05,
             mat("brass", "#8C6B3A", rough=0.35, metal=0.9),
             rot=(math.radians(90), 0, 0), verts=16, parent=hinge)
    return {"frame": frame, "hinge": hinge, "leaf": leaf}


def window(name, x, y, rot_z, w, h, z=1.5, frame_mat=None, glass=None,
           glow=None, curtains=True, bars=False):
    frame_mat = frame_mat or mat("winframe", "#3A2B22", rough=0.6)
    glass = glass or mat_glass()
    box(f"{name}_glass", (x, y, z), (w, h, 0.02), glass, bevel=0, rot_z=rot_z)
    # outer frame
    for i, (dx, dz, sx, sz) in enumerate([
            (-w / 2, z, 0.08, h + 0.14), (w / 2, z, 0.08, h + 0.14),
            (0, z + h / 2, w + 0.16, 0.08), (0, z - h / 2, w + 0.16, 0.08)]):
        box(f"{name}_fr{i}", (x + math.cos(rot_z) * dx,
                              y + math.sin(rot_z) * dx, dz),
            (sx, 0.10, sz), frame_mat, bevel=0.006, rot_z=rot_z)
    # mullions
    box(f"{name}_mull", (x, y - 0.03, z), (0.045, 0.05, h), frame_mat,
        bevel=0.004, rot_z=rot_z)
    box(f"{name}_rail", (x, y - 0.03, z + h * 0.12), (w, 0.05, 0.045),
        frame_mat, bevel=0.004, rot_z=rot_z)
    if bars:
        for i in range(4):
            bx = -w / 2 + (i + 1) * w / 5
            box(f"{name}_bar{i}", (x + math.cos(rot_z) * bx,
                                   y + math.sin(rot_z) * bx - 0.14, z),
                (0.025, 0.025, h), frame_mat, bevel=0.002, rot_z=rot_z)
    # sill
    box(f"{name}_sill", (x, y - 0.07, z - h / 2 - 0.05), (w + 0.2, 0.18, 0.06),
        frame_mat, bevel=0.008, rot_z=rot_z)
    if glow:
        plane(f"{name}_glow", (x + math.sin(rot_z) * 0.10,
                               y + math.cos(rot_z) * 0.10, z),
              (w * 0.94, h * 0.94), mat_emit(f"{name}_glowmat", glow, 2.2),
              rot=(math.radians(90), 0, rot_z))
    if curtains:
        cm = mat("curtain", "#3E2C33", rough=0.95, bump=0.25, variation="#2E2026")
        for side in (-1, 1):
            cx = x + math.cos(rot_z) * side * (w / 2 + 0.12)
            box(f"{name}_curtain{side}", (cx, y - 0.18, z + 0.05),
                (w * 0.42, 0.06, h + 0.5), cm, bevel=0.02, rot_z=rot_z)


def poster(name, x, y, z, w, h, rot_z, art_color, border="#261C18"):
    box(f"{name}_frame", (x, y, z), (w + 0.07, 0.03, h + 0.07),
        mat("posterframe", border, rough=0.5), bevel=0.006, rot_z=rot_z)
    plane(f"{name}_art", (x, y - 0.02, z), (w, h),
          mat(f"{name}_artmat", art_color, rough=0.9), rot=(math.radians(90), 0, rot_z))


def bed(name, x, y, rot_z=0.0, w=1.05, l=2.0, blanket="#4A3E44",
        sheet="#8C8478"):
    frame_mat = mat("bedframe", "#3B2B21", rough=0.55)
    box(f"{name}_frame", (x, y, 0.28), (w, l, 0.22), frame_mat, bevel=0.02,
        rot_z=rot_z)
    box(f"{name}_mattress", (x, y, 0.46), (w - 0.06, l - 0.06, 0.18),
        mat("mattress", "#B9AE9A", rough=0.95), bevel=0.04, rot_z=rot_z)
    box(f"{name}_blanket", (x, y - 0.16, 0.57), (w - 0.02, l * 0.62, 0.10),
        mat("blanket", blanket, rough=1.0, bump=0.15, noise_scale=30),
        bevel=0.05, rot_z=rot_z)
    box(f"{name}_pillow", (x, y + l / 2 - 0.28, 0.60), (w * 0.62, 0.32, 0.12),
        mat("pillow", sheet, rough=1.0), bevel=0.05, rot_z=rot_z)
    box(f"{name}_head", (x, y + l / 2 + 0.03, 0.62), (w + 0.08, 0.08, 1.16),
        frame_mat, bevel=0.03, rot_z=rot_z)


def chair(name, x, y, rot_z=0.0, seat="#4A3527"):
    m = mat_wood(f"{name}_wood", seat, "#31241A")
    box(f"{name}_seat", (x, y, 0.46), (0.44, 0.44, 0.06), m, bevel=0.01,
        rot_z=rot_z)
    for sx in (-0.18, 0.18):
        for sy in (-0.18, 0.18):
            box(f"{name}_leg{sx}{sy}", (x + sx, y + sy, 0.23),
                (0.04, 0.04, 0.46), m, bevel=0.005, rot_z=rot_z)
    box(f"{name}_back", (x, y + 0.20, 0.82), (0.44, 0.05, 0.66), m,
        bevel=0.01, rot_z=rot_z)


def stool(name, x, y, h=0.42, r=0.19, seat="#4A3527"):
    """Low backless stool so seated kids read as sitting at the table."""
    m = mat_wood(f"{name}_wood", seat, "#31241A")
    cylinder(f"{name}_seat", (x, y, h - 0.03), r, 0.06, m, verts=20)
    for i in range(4):
        ang = math.radians(45 + i * 90)
        cylinder(f"{name}_leg{i}", (x + math.cos(ang) * r * 0.7,
                                    y + math.sin(ang) * r * 0.7, (h - 0.06) / 2),
                 0.025, h - 0.06, m, verts=8)


def table(name, x, y, w=1.8, d=0.95, h=0.76, top="#4B3728"):
    m = mat_wood(f"{name}_wood", top, "#32251A")
    box(f"{name}_top", (x, y, h), (w, d, 0.06), m, bevel=0.012)
    for sx in (-1, 1):
        for sy in (-1, 1):
            box(f"{name}_leg{sx}{sy}", (x + sx * (w / 2 - 0.08),
                                        y + sy * (d / 2 - 0.08), h / 2 - 0.02),
                (0.07, 0.07, h - 0.04), m, bevel=0.006)


def shelf(name, x, y, w=1.6, h=2.0, d=0.34, rot_z=0.0):
    m = mat_wood(f"{name}_wood", "#4A3728", "#2E2118")
    box(f"{name}_back", (x, y + d / 2, h / 2), (w, 0.04, h), m, bevel=0.01,
        rot_z=rot_z)
    for i in range(5):
        z = 0.25 + i * (h - 0.3) / 4
        box(f"{name}_board{i}", (x, y, z), (w, d, 0.04), m, bevel=0.006,
            rot_z=rot_z)


def crate(name, x, y, z=0.0, s=0.5, rot_z=0.0, tone="#5A4230"):
    box(name, (x, y, z + s / 2), (s, s * 0.9, s),
        mat(f"{name}_m", tone, rough=0.9, bump=0.2, variation="#3C2D20"),
        bevel=0.012, rot_z=rot_z)


def lamp_ceiling(name, x, y, z, color="#FFE0B0", energy=55, size=0.28,
                 shade="#C9B48A"):
    box(f"{name}_cord", (x, y, z + 0.18), (0.012, 0.012, 0.36),
        mat("cord", "#14100E"), bevel=0)
    shade_mat = mat(f"{name}_shade", shade, rough=0.7, emit=0.6,
                    emit_color="#FFD9A0")
    cylinder(f"{name}_shade", (x, y, z - 0.06), 0.20, 0.20, shade_mat,
             verts=24)
    # The bulb hangs below the rim: a point light inside the closed shade
    # mesh is completely occluded and renders the room black.
    return light_point(f"{name}_light", (x, y, z - 0.27), energy, color, 0.16)


def candle(name, x, y, z):
    wax = mat("wax", "#D8C9AE", rough=0.6)
    cylinder(f"{name}_wax", (x, y, z + 0.06), 0.025, 0.12, wax, verts=12)
    light_point(f"{name}_flame", (x, y, z + 0.16), 2.2, "#FFB46B", 0.03)
    plane(f"{name}_glow", (x, y - 0.01, z + 0.16), (0.05, 0.07),
          mat_emit("flame", "#FFD9A0", 6.0, alpha=0.9))


def clock_face(name, x, y, z, rot_z=0.0, r=0.26):
    face = mat("clockface", "#E8DFC8", rough=0.5, emit=0.15,
               emit_color="#E8DFC8")
    cylinder(f"{name}_dial", (x, y, z), r, 0.05, face,
             rot=(math.radians(90), 0, rot_z), verts=32)
    ink = mat("clockink", "#191411", rough=0.6)
    for i in range(12):
        a = math.radians(i * 30)
        dx = math.cos(a) * r * 0.82
        dz = math.sin(a) * r * 0.82
        box(f"{name}_tick{i}", (x + dx, y - 0.032, z + dz),
            (0.018, 0.01, 0.045 if i % 3 == 0 else 0.025), ink, bevel=0,
            rot_z=rot_z)
    # 3:17 - minute hand at 17 min, hour hand just past 3
    minute_deg = 17 * 6
    hour_deg = (3 + 17 / 60) * 30
    for label, deg, length, wdt in [("min", minute_deg, 0.72, 0.014),
                                    ("hour", hour_deg, 0.50, 0.020)]:
        a = math.radians(90 - deg)
        hx = math.cos(a) * r * length / 2
        hz = math.sin(a) * r * length / 2
        box(f"{name}_{label}", (x + hx, y - 0.04, z + hz),
            (wdt, 0.01, r * length), ink, bevel=0,
            rot_z=rot_z, rot_y=-a)
    cylinder(f"{name}_pin", (x, y - 0.045, z), 0.016, 0.02,
             mat("pin", "#8C6B3A", metal=0.9, rough=0.3),
             rot=(math.radians(90), 0, rot_z), verts=12)


def picture(name, x, y, z, w=0.3, h=0.38, rot_z=0.0, art="#4A5A63"):
    box(f"{name}_fr", (x, y, z), (w + 0.05, 0.03, h + 0.05),
        mat("picframe", "#2A1E18", rough=0.5), bevel=0.005, rot_z=rot_z)
    plane(f"{name}_img", (x, y - 0.02, z), (w, h),
          mat(f"{name}_imgm", art, rough=0.8), rot=(math.radians(90), 0, rot_z))


def stair_flight(name, x, y, width=1.2, rise=0.19, run=0.28, steps=14,
                 rot_z=0.0, wood="#4A3324", rising=True):
    m = mat_wood(f"{name}_wood", wood, "#2E2017")
    for i in range(steps):
        yy = y + (i * run if rising else -i * run)
        z = rise * (i + 0.5)
        box(f"{name}_step{i}", (x, yy, z), (width, run, rise), m, bevel=0.008,
            rot_z=rot_z)
    # stringers
    for side in (-1, 1):
        box(f"{name}_stringer{side}", (x + side * (width / 2 + 0.04),
                                       y + (steps * run / 2),
                                       rise * steps / 2),
            (0.06, steps * run * 1.02, rise * steps * 1.05),
            m, bevel=0.01, rot_z=rot_z,
            rot_x=math.radians(-28) if rising else math.radians(28))
    # handrail
    rail = mat("rail", "#3A2A20", rough=0.45)
    box(f"{name}_rail", (x - width / 2 - 0.03, y + steps * run / 2,
                         rise * steps / 2 + 0.95),
        (0.05, steps * run * 1.04, 0.05), rail, bevel=0.01, rot_z=rot_z,
        rot_x=math.radians(-28) if rising else math.radians(28))
    for i in range(0, steps, 3):
        box(f"{name}_post{i}", (x - width / 2 - 0.03, y + i * run,
                                rise * i + 0.48), (0.035, 0.035, 0.96), rail,
            bevel=0.004)


# ---------------------------------------------------------------------------
# rooms
# ---------------------------------------------------------------------------
WALL = "#4B4640"
WALL_B = "#5A534A"
WOOD_FLOOR = "#3A2A1F"
CEIL = "#2A2724"


def _room(shell, w=6.2, d=8.0, h=2.75, wall_color=WALL, floor_color=WOOD_FLOOR,
          y=0.0, ceiling=True, skirting="#2B2620", back=True):
    wm = mat(f"wall_{wall_color}", wall_color, rough=0.92, bump=0.35,
             noise_scale=26, variation=_mix_hex(wall_color, 0.12),
             var_scale=5)
    fm = mat_wood(f"floor_{floor_color}", floor_color, "#241810")
    sm = mat(f"skirt_{skirting}", skirting, rough=0.6)
    cm = mat("ceiling", CEIL, rough=0.95, bump=0.2)
    plane(f"{shell}_floor", (0, y, 0), (w, d), fm)
    if ceiling:
        box(f"{shell}_ceil", (0, y, h), (w, d, 0.10), cm, bevel=0)
    if back:
        wall(f"{shell}_back", 0, y + d / 2, w, h, 0, wm)
    wall(f"{shell}_left", -w / 2, y, d, h, math.radians(90), wm)
    wall(f"{shell}_right", w / 2, y, d, h, math.radians(90), wm)
    if back:
        baseboard(f"{shell}_baseb", 0, y + d / 2 - 0.02, w, 0, sm)
    baseboard(f"{shell}_basel", -w / 2 + 0.02, y, d, math.radians(90), sm)
    baseboard(f"{shell}_baser", w / 2 - 0.02, y, d, math.radians(90), sm)
    return wm


def _mix_hex(h, t):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    if t >= 0:
        r, g, b = (c + (255 - c) * t for c in (r, g, b))
    else:
        r, g, b = (c * (1 + t) for c in (r, g, b))
    return "#%02X%02X%02X" % (int(r), int(g), int(b))


def mood_lights(scene, mood, center=(0, 1.0), room=True):
    """Base lighting rig.  Practicals are added by each set."""
    if mood == "dawn":
        world(scene, "#1B2430", 0.9)
    elif mood == "void":
        world(scene, "#05070B", 0.12)
    elif mood == "sick":
        world(scene, "#0B1210", 0.25)
    elif mood == "amber":
        world(scene, "#140F0A", 0.3)
    elif mood == "dark":
        world(scene, "#05080E", 0.14)
    else:
        world(scene, "#070C16", 0.22)
    if room:
        # a cool ambient bounce so the blacks keep detail
        light_area("amb_fill", (center[0] - 1.5, center[1] - 1.2, 2.6),
                   center, 46.0, "#8FA3C4", size=3.2)
    return _LIGHTS


# ---------------------------------------------------------------------------
# ENVIRONMENT BUILDERS
# ---------------------------------------------------------------------------
def ext_house(scene, mood="night"):
    begin(scene)
    mood_lights(scene, "dawn" if mood == "dawn" else "night", center=(0, 1.5),
                room=False)
    wm = mat("siding", "#3E4148", rough=0.92, bump=0.4, variation="#34373D",
             noise_scale=14)
    trim = mat("trim", "#CFC8B8", rough=0.7)
    roof = mat("roof", "#24262B", rough=0.9, bump=0.3)
    ground = mat("wet_ground", "#242A28", rough=0.22, metal=0.25, bump=0.35,
                 noise_scale=3)
    pathm = mat("path", "#3A3A38", rough=0.35, metal=0.15, bump=0.4)
    plane("lawn", (0, -4, -0.01), (26, 26), ground)
    plane("path", (0, -1.4, 0.002), (1.7, 9.0), pathm)
    # facade
    box("facade", (0, 3.6, 2.9), (9.4, 0.35, 5.8), wm, bevel=0.02)
    box("facade_upper", (0, 3.6, 5.9), (7.0, 0.35, 2.4), wm, bevel=0.02)
    box("roof", (0, 3.2, 7.3), (8.4, 4.2, 0.5), roof, bevel=0.05,
        rot_x=math.radians(-8))
    for i in range(7):
        box(f"clap{i}", (0, 3.41, 0.4 + i * 0.8), (9.4, 0.02, 0.035), trim,
            bevel=0)
    # porch
    box("porch_floor", (0, 2.3, 0.14), (4.4, 2.4, 0.28),
        mat_wood("porch_wood", "#4A3626", "#2C2016"), bevel=0.02)
    for sx in (-1.9, 1.9):
        box(f"porch_post{sx}", (sx, 2.2, 1.55), (0.16, 0.16, 3.0), trim,
            bevel=0.01)
    box("porch_roof", (0, 2.1, 3.1), (4.8, 2.8, 0.18), roof, bevel=0.02,
        rot_x=math.radians(-4))
    box("porch_rail", (-1.9, 1.0, 1.0), (0.1, 2.6, 0.08), trim, bevel=0.005)
    box("porch_rail2", (1.9, 1.0, 1.0), (0.1, 2.6, 0.08), trim, bevel=0.005)
    door("front_door", 0, 3.36, 0, mat("door", "#5A2E26", rough=0.6), trim,
         open_deg=0)
    for wx in (-2.6, 2.6):
        window(f"gf_win{wx}", wx, 3.36, 0, 0.9, 1.1, z=1.7, bars=True)
    window("up_win", 1.15, 3.36, 0, 1.0, 1.15, z=4.9)
    window("up_win2", -1.15, 3.36, 0, 1.0, 1.15, z=4.9)
    # porch lamp + interior glow
    light_point("porch_lamp", (1.5, 2.9, 2.6), 26, "#FFC98A", 0.12)
    box("porch_lamp_body", (1.5, 3.2, 2.75), (0.14, 0.14, 0.24),
        mat_emit("porchlamp", "#FFD6A0", 5.0), bevel=0.02)
    light_area("upwin_glow", (1.15, 3.0, 4.8), (1.15, 6, 3.0), 16, "#FFD2A0",
               size=0.7)
    # shrubs and fence
    hedge = mat("hedge", "#1B2A22", rough=1.0, bump=0.6, noise_scale=18)
    for i, x in enumerate((-3.6, -3.0, 3.2, 3.8)):
        sphere(f"bush{i}", (x, 2.6, 0.55), 0.75, hedge, scale=(1.1, 0.8, 0.7),
               segs=18, rings=10)
    fence = mat("fence", "#2E302C", rough=0.9)
    for i in range(9):
        box(f"fence{i}", (-5.5 + i * 1.5, -5.2, 0.7), (0.08, 0.08, 1.4), fence,
            bevel=0.004)
    box("fence_rail", (0, -5.2, 1.2), (13, 0.05, 0.09), fence, bevel=0.004)
    # streetlight far left
    light_spot("street_lamp", (-5.0, -4.6, 4.2), (-3.6, -1.2, 0), 90, "#FFC98A",
               angle=0.85, size=0.3)
    box("street_pole", (-5.0, -4.6, 2.1), (0.12, 0.12, 4.2),
        mat("metal", "#2A2C2B", metal=0.7, rough=0.4), bevel=0.01)
    return {
        "marks": {
            "porch": (0.4, 1.8, 0.28), "door": (0.0, 3.15, 0.28),
            "lawn": (0.0, -3.4, 0.0),
            "window_up": (1.15, 2.85, 4.02), "path": (-2.2, -1.4),
            "street": (0.0, -9.0),
        },
        "camera": (2.0, -8.5, 1.55), "target": (0.0, 3.3, 2.4),
        "bounds": (-9, 9, -14, 5), "lights": _LIGHTS,
    }


def foyer(scene, mood="night"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.0))
    w = 6.2
    wm = _room("foyer", w=w, d=8.2, h=2.9, wall_color="#4C4038",
               floor_color="#3B2A1E", back=False)
    wallpaper = mat("foyer_paper", "#5C5148", rough=0.95, bump=0.4,
                    noise_scale=32, variation="#4A4038")
    # back wall with the front door opening
    wall("foyer_back", 0, 4.1, w, 2.9, 0, wallpaper, door=(1.05, 2.25, 0))
    door("front_door", 0, 4.02, 0, mat("door", "#54291F", rough=0.55), trim_mat(),
         open_deg=0)
    window("foyer_window", 2.35, 4.04, 0, 0.9, 1.25, z=1.55, curtains=True)
    # hall mouth on the left: a doorway punched through the side wall
    wall("foyer_hallmouth", -3.04, 1.2, 3.0, 2.9, math.radians(90),
         wallpaper, door=(1.1, 2.2, 0.3))
    # stairs up on the left
    stair_flight("foyer_stairs", -2.1, 2.4, width=1.15, steps=14)
    # coat hooks
    for i, x in enumerate((-1.6, -1.35, -1.1)):
        box(f"hook{i}", (x, 3.9, 1.65), (0.03, 0.10, 0.03),
            mat("brass", "#8C6B3A", metal=0.9, rough=0.35), bevel=0)
        box(f"coat{i}", (x, 3.84, 1.30), (0.28, 0.08, 0.7),
            mat(f"coatm{i}", ("#3A3540", "#2E3A36", "#42302E")[i], rough=0.95),
            bevel=0.03)
    # console table + dead flowers
    table("console", 1.55, 3.6, w=1.2, d=0.4, h=0.78)
    cylinder("vase", (1.55, 3.6, 0.93), 0.09, 0.24,
             mat("vase", "#4A5A58", rough=0.3), verts=18)
    light_point("foyer_light", (0, 1.6, 2.55), 62, "#FFD9AE", 0.12)
    lamp_ceiling("foyer_lamp", 0, 1.6, 2.5, energy=0, color="#FFD9AE")
    clock_face("foyer_clock", -0.2, 4.02, 2.35, r=0.24)
    # rug
    plane("foyer_rug", (0, 1.2, 0.008), (2.6, 3.2),
          mat("rug", "#3B2B30", rough=1.0, bump=0.3, noise_scale=40))
    return {
        "marks": {"center": (0.0, 0.0), "door": (0.0, 2.7),
                  "stairfoot": (-2.1, 1.3), "window": (2.35, 2.2),
                  "window_face": (2.25, 3.62),
                  "hallmouth": (-3.0, 0.2), "westwall": (2.6, 0.0)},
        "camera": (1.4, -3.4, 1.6), "target": (0.0, 2.6, 1.7),
        "bounds": (-3, 3, -4, 4.1), "lights": _LIGHTS,
    }


def trim_mat():
    return mat("trim", "#CFC8B8", rough=0.7)


def hallway(scene, mood="night"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 3.0))
    w = 3.0
    wm = _room("hall", w=w, d=12.0, h=2.75, wall_color="#4C4038",
               floor_color="#3B2A1E", y=2.0, back=False)
    paper = mat("hall_paper", "#54483F", rough=0.95, bump=0.45,
                noise_scale=30, variation="#453A33")
    wall("hall_back", 0, 8.0, w, 2.75, 0, paper)
    wall("hall_front", 0, -4.0, w, 2.75, 0, paper, door=(1.0, 2.2, 0))
    # side doors
    for i, (yy, side) in enumerate([(0.4, -1), (2.4, 1), (4.6, -1), (6.2, 1)]):
        x = side * (w / 2)
        wall(f"hall_side{i}", x, yy + 1.0, 2.4, 2.75, math.radians(90), paper,
             door=(0.95, 2.15, 0))
        door(f"hall_door{i}", x - side * 0.001, yy + 1.0, math.radians(90),
             mat("door", "#4A2A22", rough=0.6), trim_mat(), open_deg=0)
        picture(f"hall_pic{i}", side * (w / 2 - 0.07), yy + 2.0, 1.75,
                0.32, 0.4, rot_z=math.radians(90),
                art=("#2E3A40", "#3A2E32", "#333A2E", "#2E2E3A")[i % 4])
    # mirror
    box("mirror_frame", (1.45, 2.1, 1.55), (0.06, 0.85, 1.5),
        mat("mirrorframe", "#6B5432", rough=0.4, metal=0.5), bevel=0.012)
    plane("mirror_glass", (1.41, 2.1, 1.55), (0.72, 1.36),
          mat("mirror", "#8FA2B0", rough=0.06, metal=1.0),
          rot=(math.radians(90), 0, math.radians(90)))
    # runner rug + ceiling lights
    plane("hall_runner", (0, 2.0, 0.008), (1.2, 10.5),
          mat("runner", "#3A2A2E", rough=1.0, bump=0.4, noise_scale=35))
    for i, yy in enumerate((-1.0, 2.6, 6.2)):
        lamp_ceiling(f"hall_lamp{i}", 0, yy, 2.45, energy=26, color="#FFD2A0")
    # soft bounce in front of the mirror so reflections are not black
    light_point("hall_mirror_fill", (0.35, 2.1, 1.7), 24, "#FFD8B4", 0.10)
    clock_face("hall_clock", 0.0, 7.94, 2.25, r=0.24)
    return {
        "marks": {"center": (0.0, 0.0), "far": (0.0, 6.4), "stairs": (1.7, 4.3),
                  "end": (0.0, 8.2), "mirror": (1.4, 2.1),
                  "door_left": (-2.2, 3.1), "clock": (0.0, 7.9)},
        "camera": (0.0, -2.2, 1.55), "target": (0.0, 5.0, 1.5),
        "bounds": (-1.5, 1.5, -2.2, 8.0), "lights": _LIGHTS,
    }


def stairs(scene, mood="night"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.5))
    wm = mat("stair_wall", "#4A423A", rough=0.95, bump=0.4, noise_scale=24,
             variation="#3C352E")
    w, d = 3.4, 7.0
    plane("stair_floor", (0, 0, 0), (w, 3.0), mat_wood("sf", "#3A2A1F", "#241810"))
    wall("st_left", -w / 2, 1.5, d, 2.75, math.radians(90), wm)
    wall("st_right", w / 2, 1.5, d, 2.75, math.radians(90), wm)
    wall("st_back", 0, 5.0, w, 2.75, 0, wm)
    stair_flight("main_stairs", 0, 0.2, width=1.6, steps=13, run=0.3, rise=0.2)
    box("landing", (0, 4.2, 2.5), (1.8, 1.4, 0.12),
        mat_wood("landing", "#3E2C1F", "#241810"), bevel=0.01)
    box("newel", (-0.85, 0.2, 0.55), (0.10, 0.10, 1.1),
        mat("rail", "#3A2A20", rough=0.45), bevel=0.01)
    # window on the landing wall
    window("st_window", 0.9, 4.95, 0, 0.7, 0.9, z=2.0, curtains=False)
    for i, z in enumerate((2.45, 4.3)):
        light_point(f"st_bulb{i}", (-1.2, 1.2 + i * 1.2, z), 38, "#FFCF98", 0.09)
    light_point("st_fill_low", (0.0, 0.9, 1.15), 20, "#FFD9AE", 0.12)
    light_point("st_fill_high", (0.0, 3.1, 2.35), 30, "#FFD9AE", 0.12)
    picture("st_pic", -w / 2 + 0.08, 1.4, 1.8, 0.34, 0.44,
            rot_z=math.radians(90), art="#3A3236")
    return {
        "marks": {"foot": (0.0, 0.0, 0.0), "mid": (0.0, 2.0, 1.4),
                  "top": (0.0, 4.1, 2.6)},
        "camera": (0.6, -2.4, 1.3), "target": (0.0, 3.0, 1.8),
        "bounds": (-1.7, 1.7, -2.4, 5.0), "lights": _LIGHTS,
    }


def _bedroom(scene, mood, shell, accent_light="#FFD2A0", glass_bars=False,
             desk=False):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.2))
    w = 4.6
    _room(shell, w=w, d=6.4, h=2.6, wall_color="#565049",
          floor_color="#3E2F22", back=False)
    paper = mat(f"{shell}_paper", "#5E564C", rough=0.95, bump=0.35,
                noise_scale=28, variation="#4C453D")
    wall(f"{shell}_back", 0, 3.2, w, 2.6, 0, paper,
         window=(1.7, 1.25, 1.6, 1.0))
    window(f"{shell}_win", 1.0, 3.16, 0, 1.15, 1.35, z=1.65, curtains=True,
           bars=glass_bars)
    bed(f"{shell}_bed", -0.7, 1.9, w=1.05, l=2.0,
        blanket="#4A3C44" if shell != "noor" else "#7A3B39")
    # second bed for Noor after episode 3
    if shell == "noor":
        bed(f"{shell}_bed2", 1.15, 2.1, w=0.95, l=1.9, blanket="#8C8580",
            sheet="#A39A8C")
    wardrobe = mat_wood("wardrobe", "#3A2A20", "#241A13")
    box(f"{shell}_wardrobe", (-1.9, 2.9, 1.1), (0.9, 0.55, 2.2), wardrobe,
        bevel=0.02)
    box(f"{shell}_wardrobe_door", (-1.9, 2.61, 1.1), (0.86, 0.03, 2.12),
        mat("wardrobedoor", "#33251C", rough=0.5), bevel=0.01)
    cylinder(f"{shell}_handle", (-1.62, 2.58, 1.05), 0.022, 0.03,
             mat("brass", "#8C6B3A", metal=0.9, rough=0.35),
             rot=(math.radians(90), 0, 0), verts=12)
    # toys / books
    crate(f"{shell}_toybox", 1.75, 0.9, 0.0, s=0.55, tone="#4A3A2C")
    table(f"{shell}_nightstand", -0.05, 0.65, w=0.45, d=0.4, h=0.52)
    if desk:
        table(f"{shell}_desk", 1.8, 1.2, w=1.3, d=0.6, h=0.74)
        chair(f"{shell}_chair", 1.8, 0.6, rot_z=math.radians(180))
    poster(f"{shell}_poster", -w / 2 + 0.07, 1.2, 1.9, 0.5, 0.7,
           math.radians(90), "#3B4A56")
    lamp_ceiling(f"{shell}_lamp", 0, 1.0, 2.35, energy=0, color=accent_light)
    light_point(f"{shell}_prac", (0.9, 0.9, 1.25), 14, accent_light, 0.08)
    box(f"{shell}_lampbody", (1.75, 0.65, 0.62), (0.14, 0.14, 0.24),
        mat_emit(f"{shell}_lampe", accent_light, 3.0), bevel=0.02)
    clock_face(f"{shell}_clock", -0.05, 3.16, 2.1, r=0.13)
    return {
        "marks": {"bed": (-0.7, 1.9, 0.60), "window": (1.0, 2.6),
                  "door": (0.0, -1.9), "floor": (0.3, 0.2),
                  "closet": (-1.9, 2.2), "desk": (1.7, 0.85)},
        "camera": (0.4, -2.6, 1.55), "target": (0.0, 1.8, 1.4),
        "bounds": (-2.3, 2.3, -2.6, 3.2), "lights": _LIGHTS,
    }


def bedroom_noor(scene, mood="night"):
    return _bedroom(scene, mood, "noor", accent_light="#FF9F86",
                    glass_bars=True)


def bedroom_sami(scene, mood="night"):
    return _bedroom(scene, mood, "sami", accent_light="#9FC2E0", desk=True)


def kitchen(scene, mood="dawn"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.4))
    w, d = 6.4, 7.0
    _room("kit", w=w, d=d, h=2.7, wall_color="#6A6458",
          floor_color="#59493A")
    tile = mat("tile", "#8C8878", rough=0.35, bump=0.25, noise_scale=45)
    box("kit_backsplash", (0, 3.42, 1.05), (6.4, 0.05, 0.75), tile, bevel=0)
    # counters + cabinets
    cm = mat_wood("cab", "#4C4436", "#332D24")
    for x in (-2.0, 2.1):
        box(f"counter{x}", (x, 3.0, 0.46), (2.2, 0.7, 0.92), cm, bevel=0.01)
        box(f"counttop{x}", (x, 3.0, 0.95), (2.25, 0.74, 0.06),
            mat("countertop", "#6E6A5C", rough=0.3, metal=0.1), bevel=0.01)
        for i in range(3):
            box(f"cabdoor{x}{i}", (x - 0.66 + i * 0.66, 2.64, 0.5),
                (0.58, 0.03, 0.7), mat("cabdoor", "#3C352A", rough=0.5),
                bevel=0.01)
    # sink + tap
    box("sink", (-2.0, 3.0, 0.90), (0.66, 0.46, 0.08),
        mat("sinkm", "#8E928E", rough=0.25, metal=0.8), bevel=0.02)
    cylinder("tap", (-2.0, 3.2, 1.08), 0.02, 0.32,
             mat("tapm", "#9A9E96", rough=0.2, metal=0.9), verts=12)
    # fridge
    box("fridge", (2.55, 2.6, 1.0), (0.9, 0.8, 2.0),
        mat("fridge", "#B7B2A4", rough=0.35, metal=0.35), bevel=0.02)
    box("fridge_split", (2.55, 2.19, 1.3), (0.86, 0.02, 0.02),
        mat("fridgeseam", "#6E6A60", rough=0.4), bevel=0)
    # table and chairs
    table("kit_table", 0, 1.4, w=1.9, d=1.0, h=0.76, top="#5A4632")
    for i, (x, y) in enumerate([(-1.0, 1.45), (1.0, 1.45), (0, 2.2)]):
        chair(f"kchair{i}", x, y, rot_z=math.radians(0 if i < 2 else 180))
    # the table mark sits in front of the tabletop: give those two children
    # low stools so they read as seated rather than splayed on the floor
    for i, x in enumerate((-0.31, 0.31)):
        stool(f"kstool{i}", x, 0.84)
    # clock
    clock_face("kit_clock", 0, 3.42, 2.2, r=0.2)
    # window over the sink
    window("kit_win", -2.0, 3.44, 0, 1.2, 1.0, z=1.7, curtains=True, bars=True)
    # back door
    door("kit_backdoor", -2.6, -0.4, math.radians(90),
         mat("door", "#4A3626", rough=0.6), trim_mat(), open_deg=0)
    # hanging light
    lamp_ceiling("kit_lamp", 0, 1.4, 2.35, energy=60 if mood == "dawn" else 28,
                 color="#FFE0B8", shade="#D8CDB4")
    light_area("kit_winlight", (-2.0, 3.2, 1.8), (-2.0, 0.5, 0.8), 40,
               "#9FB8D8", size=1.0)
    # small details: kettle, cups, fruit bowl
    cylinder("kettle", (-2.0, 3.0, 1.02), 0.11, 0.18,
             mat("kettle", "#7E8A86", rough=0.3, metal=0.7), verts=18)
    for i in range(5):
        cylinder(f"mug{i}", (-0.5 + i * 0.22, 1.15 + (i % 2) * 0.35, 0.82),
                 0.045, 0.10, mat("mug", "#B9AE9A", rough=0.6), verts=12)
    cylinder("bowl", (0.4, 1.75, 0.84), 0.17, 0.10,
             mat("bowl", "#5A6A62", rough=0.5), verts=20)
    return {
        "marks": {"table": (0.0, 0.66), "counter": (-2.0, 1.9),
                  "backdoor": (-2.6, -0.4), "doorway": (2.6, -1.5),
                  "fridge": (2.3, 1.7), "sink": (-2.0, 1.9)},
        "camera": (1.8, -4.0, 1.75), "target": (0.0, 1.6, 1.1),
        "bounds": (-3.2, 3.2, -4.0, 3.4), "lights": _LIGHTS,
    }


def attic(scene, mood="dark"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.2))
    w, d = 6.0, 6.4
    plane("attic_floor", (0, 0, 0), (w, d),
          mat_wood("atticfloor", "#3E2E21", "#211711", rough=0.9))
    wm = mat("attic_wall", "#4A4238", rough=1.0, bump=0.5, noise_scale=20,
             variation="#38312A")
    for side in (-1, 1):
        # sloped roof planes
        roof = box(f"attic_roof{side}", (side * 1.55, 0, 2.25),
                   (3.4, d, 0.14), wm, bevel=0.01,
                   rot_y=math.radians(side * 38))
        box(f"attic_knee{side}", (side * 2.95, 0, 0.7), (0.12, d, 1.4), wm,
            bevel=0.01)
    box("attic_back", (0, d / 2, 1.6), (w, 0.14, 3.2), wm, bevel=0.01)
    box("attic_front", (0, -d / 2, 1.6), (w, 0.14, 3.2), wm, bevel=0.01)
    # rafters
    beam = mat_wood("beam", "#3A2A1E", "#221811")
    for i in range(6):
        box(f"rafter{i}", (0, -d / 2 + 1.0 + i * 1.05, 3.3), (6.0, 0.12, 0.14),
            beam, bevel=0.01)
    box("attic_hatch", (0, -2.4, 0.10), (1.0, 1.0, 0.16), beam, bevel=0.01)
    # hatch light from below
    light_area("hatch_light", (0, -2.4, 0.4), (0, -1.4, 2.4), 110, "#FFCE96",
               size=0.7)
    # clutter
    for i, (x, y, s, rz) in enumerate([(1.6, 1.6, 0.62, 0.2), (1.9, 2.3, 0.5, -0.4),
                                       (1.2, 2.5, 0.42, 0.6), (-1.9, 2.1, 0.55, 0.1),
                                       (-1.5, 1.4, 0.4, -0.2)]):
        crate(f"attic_crate{i}", x, y, s=s, rot_z=rz,
              tone=("#5A4230", "#4A3A2C", "#3E3226")[i % 3])
    chair("attic_chair", -1.3, 1.9, rot_z=math.radians(160), seat="#4E3A28")
    # small mattress and plate
    plane("attic_bed", (0.2, 1.2, 0.02), (0.9, 1.8),
          mat("oldmattress", "#5E5648", rough=1.0, bump=0.4))
    cylinder("plate", (0.5, 1.6, 0.06), 0.12, 0.03,
             mat("plate", "#8E8A7C", rough=0.6), verts=18)
    # hanging bulb (flicker target)
    lamp_ceiling("attic_lamp", 0, 0.9, 2.55, energy=55, color="#FFC98A")
    # tiny dormer window
    window("attic_win", 2.4, 3.15, math.radians(-90), 0.7, 0.8, z=2.0,
           curtains=False)
    # boxes with wall marks
    poster("attic_photo", 0.9, 3.1, 1.5, 0.35, 0.45, 0, "#3A3A42")
    light_area("attic_moon", (2.0, 2.0, 2.4), (0, 0.5, 0.6), 42, "#8FA6C8",
               size=0.7)
    return {
        "marks": {"center": (0.0, 0.6), "hatch": (0.0, -1.8),
                  "chair": (-1.0, 1.7), "boxes": (1.3, 1.7),
                  "eave": (-2.2, 1.0), "lamp": (0.0, 2.4)},
        "camera": (0.8, -3.0, 1.7), "target": (0.0, 1.2, 1.3),
        "bounds": (-2.8, 2.8, -3.0, 3.2), "lights": _LIGHTS,
    }


def basement(scene, mood="sick"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 0.8))
    w, d = 6.0, 6.8
    plane("bsmt_floor", (0, 0, 0), (w, d),
          mat("bsmtfloor", "#3A3A36", rough=0.35, metal=0.1, bump=0.3,
              noise_scale=6))
    wm = mat("bsmt_wall", "#3E423C", rough=0.98, bump=0.55, noise_scale=12,
             variation="#30342F")
    box("bsmt_back", (0, d / 2, 1.6), (w, 0.16, 3.2), wm, bevel=0.01)
    box("bsmt_left", (-w / 2, 0, 1.6), (0.16, d, 3.2), wm, bevel=0.01)
    box("bsmt_right", (w / 2, 0, 1.6), (0.16, d, 3.2), wm, bevel=0.01)
    box("bsmt_ceil", (0, 0, 3.0), (w, d, 0.14),
        mat("bsmtceil", "#2A2C28", rough=1.0, bump=0.3), bevel=0.01)
    # pipes
    pipe = mat("pipe", "#5E645C", rough=0.45, metal=0.7)
    for i, (y, z) in enumerate([(2.6, 2.75), (1.2, 2.65), (0.2, 2.8)]):
        cylinder(f"pipe{i}", (0, y, z), 0.055, w, pipe,
                 rot=(0, math.radians(90), 0), verts=14)
    # stairs down at the back
    stair_flight("bsmt_stairs", 0, -2.0, width=1.1, steps=8, rise=0.22,
                 run=0.28, rising=False, wood="#3A3026")
    # drain + wet floor
    cylinder("drain", (1.5, 2.1, 0.01), 0.34, 0.04,
             mat("drainm", "#242826", rough=0.5, metal=0.6), verts=28)
    for i in range(8):
        a = 2 * math.pi * i / 8
        box(f"drain_bar{i}", (1.5 + math.cos(a) * 0.2, 2.1 + math.sin(a) * 0.2,
                              0.045), (0.05, 0.36, 0.03),
            mat("iron", "#1E201E", rough=0.7, metal=0.5), bevel=0,
            rot_z=a)
    plane("bsmt_water", (0.8, 0.9, 0.012), (2.8, 3.4),
          mat("water", "#182422", rough=0.06, metal=0.6, bump=0.15,
              noise_scale=8))
    # shelves + jars
    shelf("bsmt_shelf", -2.1, 1.7, w=1.7, h=1.9, d=0.35)
    for i in range(6):
        cylinder(f"jar{i}", (-2.6 + i * 0.2, 1.7, 0.55 + (i % 2) * 0.65),
                 0.07, 0.2, mat("jarglass", "#4A5A52", rough=0.15,
                                transmission=0.4, alpha=0.7), verts=14)
    # old boiler
    box("boiler", (-1.9, -1.9, 0.9), (0.8, 0.8, 1.8),
        mat("boiler", "#4E5A50", rough=0.5, metal=0.4), bevel=0.03)
    lamp_ceiling("bsmt_lamp", 0, 2.0, 2.62, energy=36, color="#CFE0C8",
                 shade="#8E9A84")
    # water stains
    for i, (x, y, z, sx, sz) in enumerate([(-2.9, 3.3, 1.9, 0.5, 0.8),
                                           (1.5, 3.3, 1.2, 0.7, 1.1)]):
        plane(f"stain{i}", (x, y - 0.01, z), (sx, sz),
              mat(f"stainm{i}", "#2A3028", rough=1.0, alpha=0.55),
              rot=(math.radians(90), 0, 0))
    return {
        "marks": {"center": (0.0, -0.4), "drain": (1.5, 1.4),
                  "bulb": (0.0, 2.0), "stairs": (0.0, -2.6, -0.55),
                  "shelf": (-1.7, 1.3), "water": (0.9, 0.4)},
        "camera": (1.2, -2.9, 1.6), "target": (0.2, 1.2, 1.0),
        "bounds": (-3.0, 3.0, -2.9, 3.4), "lights": _LIGHTS,
    }


def garden(scene, mood="night"):
    begin(scene)
    mood_lights(scene, "dark" if mood != "dawn" else "dawn",
                center=(0, 2.0), room=False)
    grass = mat("grass", "#1E2A20", rough=1.0, bump=0.6, noise_scale=26,
                variation="#16211A")
    plane("garden_lawn", (0, 1.0, 0), (16, 16), grass)
    path = mat("gardenpath", "#353a34", rough=0.3, metal=0.1, bump=0.4)
    plane("garden_path", (1.2, 0.0, 0.004), (1.0, 8.0), path)
    # hedge wall
    hedge = mat("gardenhedge", "#1A241C", rough=1.0, bump=0.7,
                noise_scale=16, variation="#121A14")
    for i in range(9):
        box(f"hedge{i}", (-2.6 + i * 0.68, 4.6, 1.0), (0.72, 0.9, 2.0),
            hedge, bevel=0.12, rot_z=0.03 * (i % 2))
    # tree
    trunk = mat("trunk", "#2A211A", rough=0.95, bump=0.4)
    cylinder("tree_trunk", (-2.6, 1.4, 1.4), 0.24, 3.0, trunk, verts=16)
    for i, (x, y, z, sc) in enumerate([(-2.7, 1.5, 3.1, 1.5),
                                        (-1.9, 1.1, 3.4, 1.1),
                                        (-3.2, 1.9, 3.6, 1.0)]):
        sphere(f"canopy{i}", (x, y, z), sc, hedge, scale=(1.0, 0.9, 0.7),
               segs=18, rings=10)
    # garden lamp on the house wall
    light_point("garden_lamp", (2.4, -1.0, 2.4), 22, "#FFC98A", 0.1)
    box("garden_lampbody", (2.4, -1.0, 2.4), (0.12, 0.12, 0.2),
        mat_emit("gardenlamp", "#FFD0A0", 4.0), bevel=0.02)
    # house wall on -Y (behind camera side) with the lit window
    house = mat("gardenhouse", "#3A3C40", rough=0.95, bump=0.3)
    box("garden_house", (0, -2.2, 3.0), (14, 0.4, 6.0), house, bevel=0.02)
    window("garden_window", 2.0, -1.98, math.radians(180), 1.3, 1.4, z=1.9,
           curtains=False)
    light_area("garden_winlight", (2.0, -2.4, 2.0), (2.0, 0.5, 1.0), 45,
               "#FFCE96", size=1.2)
    # gate
    gate = mat("gate", "#2E302C", rough=0.8, metal=0.3)
    for side in (-1, 1):
        box(f"gate_post{side}", (side * 1.2, 6.2, 1.2), (0.14, 0.14, 2.4),
            gate, bevel=0.01)
    for i in range(6):
        box(f"gate_bar{i}", (-1.0 + i * 0.4, 6.2, 1.1), (0.04, 0.04, 2.2),
            gate, bevel=0.004)
    # dry circle in wet grass (story clue)
    plane("dry_circle", (0, 2.2, 0.006), (1.4, 1.4),
          mat("drygrass", "#4A4A3A", rough=1.0, bump=0.4))
    return {
        "marks": {"lawn": (0.0, 2.2), "window_up": (2.0, -1.0),
                  "tree": (-2.5, 1.3), "gate": (0.0, 6.5),
                  "path": (1.2, 0.0), "hedge": (-1.6, 4.4)},
        "camera": (0.4, -4.0, 1.6), "target": (0.0, 2.2, 1.2),
        "bounds": (-8, 8, -6, 7), "lights": _LIGHTS,
    }


def void_hall(scene, mood="void"):
    begin(scene)
    mood_lights(scene, "void", center=(0, 3.0))
    w, d = 2.6, 16.0
    wm = mat("void_wall", "#3A3C42", rough=0.98, bump=0.4, noise_scale=14,
             variation="#2C2E34")
    plane("void_floor", (0, 3.0, 0), (w, d),
          mat_wood("voidfloor", "#2E2A28", "#1A1817"))
    box("void_ceil", (0, 3.0, 2.7), (w, d, 0.12),
        mat("voidceil", "#1E2024", rough=1.0), bevel=0)
    for side in (-1, 1):
        box(f"void_wall{side}", (side * w / 2, 3.0, 1.35),
            (0.12, d, 2.7), wm, bevel=0.01)
    # a repeating sequence of doors and frames to sell the loop
    for i, yy in enumerate((0.5, 3.5, 6.5, 9.5, 12.5)):
        for side in (-1, 1):
            door(f"void_door{i}{side}", side * (w / 2 - 0.06), yy,
                 math.radians(90 * side), mat("voiddoor", "#2E2A2C", rough=0.7),
                 mat("voidtrim", "#5A564C", rough=0.7), open_deg=0)
        box(f"void_light{i}", (0, yy + 1.4, 2.6), (0.22, 0.22, 0.05),
            mat_emit(f"voidlight{i}", "#FFC98A", 3.5), bevel=0.01)
        light_point(f"void_bulb{i}", (0, yy + 1.4, 2.52), 18, "#FFC98A", 0.06)
    # far wall, no exit
    box("void_end", (0, 10.9, 1.35), (w, 0.12, 2.7), wm, bevel=0.01)
    return {
        "marks": {"center": (0.0, 0.0), "end": (0.0, 6.5),
                  "door_left": (-0.9, 3.2), "door_right": (0.9, 3.2),
                  "far": (0.0, 9.6)},
        "camera": (0.0, -2.6, 1.55), "target": (0.0, 6.0, 1.4),
        "bounds": (-1.3, 1.3, -2.6, 10.9), "lights": _LIGHTS,
    }


def living(scene, mood="amber"):
    begin(scene)
    mood_lights(scene, mood, center=(0, 1.0))
    w, d = 6.0, 6.6
    _room("liv", w=w, d=d, h=2.65, wall_color="#5A5044",
          floor_color="#3E2F22", back=False)
    paper = mat("liv_paper", "#5C5246", rough=0.95, bump=0.4,
                noise_scale=30, variation="#4A4238")
    wall("liv_back", 0, 3.3, w, 2.65, 0, paper,
         window=(1.8, 1.3, 1.35, 1.9))
    window("liv_window", 1.9, 3.26, 0, 1.35, 1.35, z=1.5, curtains=True)
    # sofa
    sofa = mat("sofa", "#4A3E38", rough=0.95, bump=0.25, noise_scale=22)
    box("sofa_seat", (-1.7, 1.5, 0.42), (2.3, 0.95, 0.35), sofa, bevel=0.08)
    box("sofa_back", (-1.7, 1.95, 0.78), (2.3, 0.28, 0.75), sofa, bevel=0.08)
    for side in (-1, 1):
        box(f"sofa_arm{side}", (-1.7 + side * 1.18, 1.5, 0.62),
            (0.24, 1.0, 0.55), sofa, bevel=0.06)
    # coffee table
    table("liv_table", 0.0, 0.7, w=1.3, d=0.7, h=0.44, top="#3E2E22")
    # bookshelf
    shelf("liv_shelf", 2.2, 2.9, w=1.6, h=2.2, d=0.4)
    for i in range(7):
        box(f"book{i}", (1.6 + (i % 4) * 0.28, 2.85, 0.6 + (i // 4) * 0.62),
            (0.12, 0.24, 0.34), mat(f"bookm{i}", ("#5A2E2A", "#2E3A5A",
                                                 "#4A422E", "#2E4A3A")[i % 4],
                                    rough=0.8), bevel=0.006,
            rot_z=0.05 * (i % 3))
    poster("liv_poster", -2.9, 1.9, 1.9, 0.55, 0.75, math.radians(90),
           "#3A4A52")
    # TV, dark
    box("tv", (1.9, 0.6, 0.85), (1.1, 0.08, 0.65),
        mat("tv", "#0C0E12", rough=0.2, metal=0.4), bevel=0.01)
    table("tv_stand", 1.9, 0.75, w=1.3, d=0.45, h=0.42, top="#2E241C")
    lamp_ceiling("liv_lamp", 0, 1.0, 2.35, energy=24, color="#FFCE98")
    light_area("liv_windowlight", (1.9, 3.1, 1.6), (1.4, 0.5, 1.0), 30,
               "#8FA6C8", size=1.0)
    return {
        "marks": {"center": (0.0, 0.0), "sofa": (-1.7, 0.8),
                  "window": (1.9, 2.1), "door": (0.0, -1.7),
                  "tv": (1.9, 0.6)},
        "camera": (1.2, -3.2, 1.6), "target": (0.0, 1.6, 1.4),
        "bounds": (-3.0, 3.0, -3.2, 3.3), "lights": _LIGHTS,
    }


BUILDERS = {
    "ext_house": ext_house, "foyer": foyer, "hallway": hallway, "stairs": stairs,
    "bedroom_noor": bedroom_noor, "bedroom_sami": bedroom_sami,
    "kitchen": kitchen, "attic": attic, "basement": basement,
    "garden": garden, "void_hall": void_hall, "living": living,
}


def build(key: str, scene, mood: str = "night") -> dict:
    if key not in BUILDERS:
        raise KeyError(f"unknown environment {key}")
    env = BUILDERS[key](scene, mood)
    env["key"] = key
    env["mood"] = mood
    return env
