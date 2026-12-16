"""Small 2D vector-drawing layer on top of Blender (bpy).

Everything is built in the XY plane and rendered with an orthographic camera
looking down -Z.  Materials are flat Emission shaders (optionally with a
vertical/horizontal gradient or alpha), so Cycles renders them noise-free and
very fast while giving crisp anti-aliased vector edges.

World units: 1 unit = 100 px on a 1080x1920 canvas (view = 10.8 x 19.2 units).
"""
from __future__ import annotations

import math
import os
from contextlib import contextmanager

import bpy

# ---------------------------------------------------------------------------
# z-ordering: every shape gets a slightly larger z than the previous one
# ---------------------------------------------------------------------------
_STATE = {"zbase": 0.0, "seq": 0, "font": None, "font_bold": None, "target_scene": None}


def next_z() -> float:
    _STATE["seq"] += 1
    return _STATE["zbase"] + _STATE["seq"] * 0.0006


@contextmanager
def layer(base: float):
    old_base, old_seq = _STATE["zbase"], _STATE["seq"]
    _STATE["zbase"], _STATE["seq"] = float(base), 0
    try:
        yield
    finally:
        _STATE["zbase"], _STATE["seq"] = old_base, old_seq


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------
_MATS: dict = {}


def _srgb(hex_color: str):
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (lin(r), lin(g), lin(b), 1.0)


def make_material(color: str, alpha: float = 1.0, grad: str | None = None,
                  grad_axis: str = "Y", grad_mid: str | None = None,
                  strength: float = 1.0):
    """Flat emission material, optional gradient (color -> grad along axis)."""
    key = (color, round(alpha, 4), grad, grad_axis, grad_mid, round(strength, 3))
    if key in _MATS:
        return _MATS[key]
    name = f"m_{color.lstrip('#')}_{len(_MATS):03d}"
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    em.inputs["Color"].default_value = _srgb(color)
    if grad:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = _srgb(color)
        ramp.color_ramp.elements[1].position = 1.0
        ramp.color_ramp.elements[1].color = _srgb(grad)
        if grad_mid:
            e = ramp.color_ramp.elements.new(0.5)
            e.color = _srgb(grad_mid)
        if grad_axis == "Y":
            nt.links.new(sep.outputs["Y"], ramp.inputs["Fac"])
        else:
            nt.links.new(sep.outputs["X"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], em.inputs["Color"])
    if alpha < 0.999:
        tr = nt.nodes.new("ShaderNodeBsdfTransparent")
        mix = nt.nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = alpha
        nt.links.new(tr.outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], out.inputs["Surface"])
    else:
        nt.links.new(em.outputs[0], out.inputs["Surface"])
    # transparent shadow trick (irrelevant for emission, keeps Cycles cheap)
    m.use_backface_culling = False
    _MATS[key] = m
    return m


def _mat(color, alpha=1.0, grad=None, grad_axis="Y", grad_mid=None, strength=1.0):
    return make_material(color, alpha, grad, grad_axis, grad_mid, strength)


# ---------------------------------------------------------------------------
# Scene / collection helpers
# ---------------------------------------------------------------------------
def _link(obj, parent=None):
    # _STATE["target_scene"] lets export_blend.py build into a newly created
    # scene in background mode (where bpy.context.window / context.scene cannot
    # be switched to our scene).
    scene = _STATE.get("target_scene") or bpy.context.scene
    (parent.users_collection[0] if parent else scene.collection).objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def empty(name: str, x: float = 0.0, y: float = 0.0, z: float = 0.0, parent=None):
    e = bpy.data.objects.new(name, None)
    e.empty_display_size = 0.3
    e.location = (x, y, z)
    return _link(e, parent)


def set_hidden(objs, hidden: bool):
    if isinstance(objs, (list, tuple, set)):
        for o in objs:
            o.hide_render = hidden
            o.hide_viewport = hidden
    else:
        objs.hide_render = hidden
        objs.hide_viewport = hidden


def set_pivot(objs, hidden: bool):
    """Hide every object in a group except the first (kept as rotation pivot)."""
    for i, o in enumerate(objs):
        set_hidden(o, hidden or i > 0)


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------
def _mesh_obj(name, verts, faces, color, parent=None, loc=(0, 0), z=0.0,
              alpha=1.0, rot=0.0, grad=None, grad_axis="Y", strength=1.0,
              grad_mid=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = (loc[0], loc[1], z)
    if rot:
        ob.rotation_euler[2] = math.radians(rot)
    ob.data.materials.append(_mat(color, alpha, grad, grad_axis, grad_mid, strength))
    _link(ob, parent)
    return ob


def poly(name, pts, color, z=None, parent=None, origin=None, rot=0.0, alpha=1.0,
         grad=None, grad_axis="Y", strength=1.0, grad_mid=None):
    """Filled polygon from world-relative points. Origin defaults to bbox centre."""
    z = next_z() if z is None else z
    if origin is None:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        origin = ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)
    verts = [(p[0] - origin[0], p[1] - origin[1], 0.0) for p in pts]
    faces = [tuple(range(len(verts)))]
    return _mesh_obj(name, verts, faces, color, parent, origin, z, alpha, rot,
                     grad, grad_axis, strength, grad_mid)


def rect(name, x, y, w, h, color, z=None, parent=None, rot=0.0, alpha=1.0,
         grad=None, grad_axis="Y", strength=1.0, grad_mid=None, local=False):
    """Rectangle centred at (x, y). With local=True coords are parent-local."""
    z = next_z() if z is None else z
    pts = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    return poly(name, pts, color, z=z, parent=parent, origin=(0, 0), rot=rot,
                alpha=alpha, grad=grad, grad_axis=grad_axis, strength=strength,
                grad_mid=grad_mid) if local else poly(
        name, [(x + px, y + py) for px, py in pts], color, z=z, parent=parent,
        origin=(x, y), rot=rot, alpha=alpha, grad=grad, grad_axis=grad_axis,
        strength=strength, grad_mid=grad_mid)


def rrect_pts(x, y, w, h, r, seg=6):
    r = min(r, w / 2.0, h / 2.0)
    pts = []
    corners = [(x + w / 2 - r, y + h / 2 - r, 0), (x - w / 2 + r, y + h / 2 - r, 90),
               (x - w / 2 + r, y - h / 2 + r, 180), (x + w / 2 - r, y - h / 2 + r, 270)]
    for cx, cy, a0 in corners:
        for i in range(seg + 1):
            a = math.radians(a0 + 90.0 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def rrect(name, x, y, w, h, r, color, z=None, parent=None, rot=0.0, alpha=1.0,
          grad=None, grad_axis="Y", strength=1.0, grad_mid=None, local=False):
    """Rounded rectangle centred at (x, y)."""
    z = next_z() if z is None else z
    pts = rrect_pts(x, y, w, h, r)
    return poly(name, pts, color, z=z, parent=parent, origin=(x, y), rot=rot,
                alpha=alpha, grad=grad, grad_axis=grad_axis, strength=strength,
                grad_mid=grad_mid)


def ellipse_pts(cx, cy, rx, ry, seg=40, a0=0.0, a1=360.0):
    pts = []
    full = abs(a1 - a0) >= 359.999
    n = seg if full else seg + 1
    for i in range(n):
        a = math.radians(a0 + (a1 - a0) * i / max(1, (seg if full else seg)))
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    return pts


def ellipse(name, x, y, rx, ry, color, z=None, parent=None, rot=0.0, alpha=1.0,
            grad=None, grad_axis="Y", strength=1.0, grad_mid=None, seg=44):
    z = next_z() if z is None else z
    pts = ellipse_pts(x, y, rx, ry, seg=seg)
    return poly(name, pts, color, z=z, parent=parent, origin=(x, y), rot=rot,
                alpha=alpha, grad=grad, grad_axis=grad_axis, strength=strength,
                grad_mid=grad_mid)


def circle(name, x, y, r, color, z=None, parent=None, rot=0.0, alpha=1.0,
           grad=None, grad_axis="Y", strength=1.0, grad_mid=None, seg=44):
    return ellipse(name, x, y, r, r, color, z=z, parent=parent, rot=rot, alpha=alpha,
                   grad=grad, grad_axis=grad_axis, strength=strength,
                   grad_mid=grad_mid, seg=seg)


def arc_pts(cx, cy, r, a0, a1, n=24, ry=None):
    ry = r if ry is None else ry
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# ---------------------------------------------------------------------------
# Strokes (curves with round bevel) - limbs, outlines, rails, rain streaks
# ---------------------------------------------------------------------------
def _curve_obj(name, polylines, width, color, z=None, parent=None, loc=(0, 0),
               alpha=1.0, cyclic=False, res=2, grad=None, strength=1.0):
    z = next_z() if z is None else z
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 2
    cu.bevel_depth = width / 2.0
    cu.bevel_resolution = res
    cu.use_fill_caps = True
    for pts in polylines:
        sp = cu.splines.new("POLY")
        sp.points.add(len(pts) - 1)
        for i, p in enumerate(pts):
            sp.points[i].co = (p[0] - loc[0], p[1] - loc[1], 0.0, 1.0)
        sp.use_cyclic_u = cyclic
        sp.use_smooth = True
    ob = bpy.data.objects.new(name, cu)
    ob.location = (loc[0], loc[1], z)
    cu.materials.append(_mat(color, alpha, grad, "Y", None, strength))
    _link(ob, parent)
    return ob


def line(name, pts, width, color, z=None, parent=None, alpha=1.0, cyclic=False,
         res=3, grad=None, strength=1.0, origin=None):
    """Stroked polyline.  Default origin is (0, 0) so parented strokes stay at
    their parent-local coordinates; pass origin='center' for world-space lines
    that you want to rotate around their own centre."""
    z = next_z() if z is None else z
    if origin == "center":
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        return _curve_obj(name, [pts], width, color, z=z, parent=parent, loc=(cx, cy),
                          alpha=alpha, cyclic=cyclic, res=res, grad=grad, strength=strength)
    return _curve_obj(name, [pts], width, color, z=z, parent=parent, loc=(0, 0),
                      alpha=alpha, cyclic=cyclic, res=res, grad=grad, strength=strength)


def multilines(name, lines, width, color, z=None, alpha=1.0, res=1, cyclic=False,
               strength=1.0):
    z = next_z() if z is None else z
    return _curve_obj(name, lines, width, color, z=z, loc=(0, 0), alpha=alpha,
                      cyclic=cyclic, res=res, strength=strength)


def ring(name, x, y, r, width, color, z=None, parent=None, alpha=1.0, seg=48,
         res=3, grad=None, strength=1.0, ry=None):
    z = next_z() if z is None else z
    ry = r if ry is None else ry
    pts = [(x + (r - width / 2) * math.cos(2 * math.pi * i / seg),
            y + (ry - width / 2) * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    return _curve_obj(name, [pts], width, color, z=z, parent=parent, loc=(0, 0),
                      alpha=alpha, cyclic=True, res=res, grad=grad, strength=strength)


def arc(name, x, y, r, a0, a1, width, color, z=None, parent=None, n=20, ry=None,
        alpha=1.0):
    pts = arc_pts(x, y, r, a0, a1, n=n, ry=ry)
    return line(name, pts, width, color, z=z, parent=parent, alpha=alpha)


def multipoly(name, polys, color, z=None, alpha=1.0, grad=None, grad_axis="Y",
              strength=1.0):
    """Many disjoint filled polygons merged into a single mesh object."""
    z = next_z() if z is None else z
    verts, faces = [], []
    for pts in polys:
        base = len(verts)
        verts.extend((p[0], p[1], 0.0) for p in pts)
        faces.append(tuple(range(base, base + len(pts))))
    return _mesh_obj(name, verts, faces, color, None, (0, 0), z, alpha, 0.0,
                     grad, grad_axis, strength)


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------
_FONT_CANDIDATES = [
    os.environ.get("RIDDLE_FONT", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "DejaVuSans-Bold.ttf"),
]


def get_font():
    if _STATE["font"] is None:
        f = None
        for p in _FONT_CANDIDATES:
            if p and os.path.exists(p):
                try:
                    f = bpy.data.fonts.load(p)
                    break
                except Exception:
                    pass
        _STATE["font"] = f if f is not None else False
    return _STATE["font"] or None


def text(name, body, x, y, size, color, z=None, parent=None, align="CENTER",
         valign="CENTER", rot=0.0, alpha=1.0, spacing=1.0, strength=1.0):
    z = next_z() if z is None else z
    cu = bpy.data.curves.new(name, "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    cu.align_y = valign
    cu.space_character = spacing
    cu.extrude = 0.0
    f = get_font()
    if f is not None:
        cu.font = f
    ob = bpy.data.objects.new(name, cu)
    ob.location = (x, y, z)
    if rot:
        ob.rotation_euler[2] = math.radians(rot)
    cu.materials.append(_mat(color, alpha))
    _link(ob, parent)
    return ob


# ---------------------------------------------------------------------------
# Scene + camera + render setup
# ---------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _MATS.clear()
    _STATE.update({"zbase": 0.0, "seq": 0, "font": None, "target_scene": None})
    scene = bpy.context.scene
    return scene


def setup_render(scene, width, height, samples=8):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    # OIDN cleans up the stochastic grain from stacked semi-transparent
    # overlays (flags, glows, tints) while keeping flat vector edges crisp.
    try:
        scene.cycles.use_denoising = True
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        try:
            scene.cycles.denoising_prefilter = "FAST"
        except Exception:
            pass
    except Exception:
        scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 1
    scene.cycles.diffuse_bounces = 0
    scene.cycles.glossy_bounces = 0
    scene.cycles.transmission_bounces = 0
    scene.cycles.volume_bounces = 0
    scene.cycles.transparent_max_bounces = 32
    scene.cycles.pixel_filter_type = "BLACKMAN_HARRIS"
    scene.cycles.filter_width = 1.3
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = 100
    scene.render.fps = 30
    scene.render.fps_base = 1.0
    scene.render.film_transparent = False
    scene.render.use_motion_blur = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 25
    scene.render.use_file_extension = True
    scene.render.threads_mode = "AUTO"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.display_settings.display_device = "sRGB"
    world = bpy.data.worlds.new("FlatWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.0, 0.0, 0.0, 1.0)
        bg.inputs[1].default_value = 0.0
    scene.world = world
    return scene


def make_camera(scene, cx=5.4, cy=9.6, scale=19.2):
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = scale
    cam_data.clip_start = 0.1
    cam_data.clip_end = 200.0
    cam = bpy.data.objects.new("Cam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (cx, cy, 80.0)
    cam.rotation_euler = (0.0, 0.0, 0.0)
    scene.camera = cam
    return cam


def set_cam(cam, cx, cy, scale):
    cam.location = (cx, cy, 80.0)
    cam.data.ortho_scale = scale


def render_still(scene, path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
