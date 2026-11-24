# SPDX-License-Identifier: GPL-3.0-or-later
"""Strain colours (spec 5.5): the scale, the colour attribute on the model and the layout preview object.
color() is pure; the other functions need bpy (imported inside them so the pure tests can import this module)."""
try:
    import numpy as np
except ImportError:          # plain python3 (pure tests): only color() and hexcolor() are used there
    np = None

from .. import const


def color(e_pct, sgn, lim_pct):
    """RGB 0..1. m = strain / limit: white at 0, light blue (compress, sgn > 0) or orange (stretch, sgn < 0) at
    m = 1, red from 1 to 2, dark red from 2 on."""
    m = e_pct / max(lim_pct, 1e-9)
    if m <= 1:
        tgt = (90, 170, 255) if sgn > 0 else (255, 160, 60)
        c = tuple(255 + (t - 255) * m for t in tgt)
    elif m < 2:
        c = (230, 60 * (2 - m), 40 * (2 - m))
    else:
        c = (130, 0, 0)
    return tuple(x / 255.0 for x in c)


def hexcolor(e_pct, sgn, lim_pct):
    return "#%02x%02x%02x" % tuple(int(round(x * 255)) for x in color(e_pct, sgn, lim_pct))


def colors(e_pct, sgn, lim_pct):
    """Vectorised color(): arrays of strain % and sign -> (n, 4) RGBA 0..1."""
    e = np.asarray(e_pct, float)
    s = np.asarray(sgn, float)
    m = e / max(lim_pct, 1e-9)
    out = np.ones((len(e), 4))
    blue = np.array([90, 170, 255]) / 255.0
    orange = np.array([255, 160, 60]) / 255.0
    tgt = np.where(s[:, None] > 0, blue[None, :], orange[None, :])
    mm = np.clip(m, 0, 1)[:, None]
    out[:, :3] = 1 + (tgt - 1) * mm
    mid = (m > 1) & (m < 2)
    out[mid, 0] = 230 / 255.0
    out[mid, 1] = 60 * (2 - m[mid]) / 255.0
    out[mid, 2] = 40 * (2 - m[mid]) / 255.0
    hi = m >= 2
    out[hi, :3] = np.array([130, 0, 0]) / 255.0
    return out


PREV = "patternflat_prev_color"


def write_attribute(me, face_rgba, make_active=False):
    """Colour attribute const.STRAIN_ATTR (CORNER, BYTE_COLOR, one colour per face) on mesh `me`. face_rgba:
    (n faces, 4). The active and the render colour attribute of the user's mesh are not changed (finding 10 of
    the 0.1.0 review): 'Show strain colors' makes it active (show_attribute), Clear gives the old one back."""
    import bpy  # noqa: F401
    name = const.STRAIN_ATTR
    ca = me.color_attributes
    render0 = ca.render_color_index if len(ca) else -1
    render_name = ca[render0].name if 0 <= render0 < len(ca) else None
    active0 = ca.active_color.name if ca.active_color is not None else None
    at = ca.get(name)
    if at is not None and (at.domain != 'CORNER' or at.data_type != 'BYTE_COLOR'):
        ca.remove(at)
        at = None
    if at is None:
        at = ca.new(name=name, type='BYTE_COLOR', domain='CORNER')
    nl = len(me.loops)
    lp = np.empty(len(me.polygons), np.int64)
    me.polygons.foreach_get('loop_total', lp)
    per_loop = np.repeat(np.asarray(face_rgba, np.float32), lp, axis=0)
    if len(per_loop) != nl:
        return False
    # BYTE_COLOR stores sRGB; 'color_srgb' takes the values as they are (4.0+)
    key = 'color_srgb' if hasattr(at.data[0] if nl else None, 'color_srgb') else 'color'
    at.data.foreach_set(key, per_loop.ravel())
    try:
        if make_active or active0 is None:
            ca.active_color = ca[name]
        elif active0 != name:
            ca.active_color = ca[active0]
        if render_name is not None and render_name != name:
            ca.render_color_index = ca.find(render_name)
        elif make_active:
            ca.render_color_index = ca.find(name)
    except (AttributeError, TypeError, KeyError):
        pass
    me.update()
    return True


def show_attribute(me):
    """Make the strain colours the active colour attribute (viewport display); the previous one is remembered on
    the mesh and given back by remove_attribute()."""
    ca = me.color_attributes
    cur = ca.active_color.name if ca.active_color is not None else ""
    if cur != const.STRAIN_ATTR and PREV not in me:
        me[PREV] = cur
    ca.active_color = ca[const.STRAIN_ATTR]


def remove_attribute(me):
    ca = me.color_attributes
    at = ca.get(const.STRAIN_ATTR)
    prev = me.get(PREV)
    if PREV in me:
        del me[PREV]
    if at is not None:
        ca.remove(at)
        if prev and prev in ca:
            try:
                ca.active_color = ca[prev]
            except (AttributeError, TypeError, KeyError):
                pass
        return True
    return False


def has_attribute(ob):
    return ob is not None and ob.type == 'MESH' and const.STRAIN_ATTR in ob.data.color_attributes


def preview_object(context, tris, rgba, lines, mm_per_unit, origin):
    """Mesh object const.LAYOUT_NAME: flattened triangles (mm, layout position) with the strain colours, plus
    sheet outlines as loose edges. Placed in the XY plane at `origin` (Blender units). Replaces an old one."""
    import bpy
    remove_preview()
    me = bpy.data.meshes.new(const.LAYOUT_NAME)
    s = 1.0 / max(mm_per_unit, 1e-12)
    verts, faces, edges = [], [], []
    for t in tris:
        b = len(verts)
        verts += [(origin[0] + x * s, origin[1] + y * s, origin[2]) for x, y in t]
        faces.append((b, b + 1, b + 2))
    for a, b in lines:
        k = len(verts)
        verts += [(origin[0] + a[0] * s, origin[1] + a[1] * s, origin[2]),
                  (origin[0] + b[0] * s, origin[1] + b[1] * s, origin[2])]
        edges.append((k, k + 1))
    me.from_pydata(verts, edges, faces)
    me.update()
    if faces:
        write_attribute(me, rgba, make_active=True)
    ob = bpy.data.objects.new(const.LAYOUT_NAME, me)
    context.scene.collection.objects.link(ob)
    return ob


def remove_preview():
    import bpy
    ob = bpy.data.objects.get(const.LAYOUT_NAME)
    if ob is not None:
        me = ob.data if ob.type == 'MESH' else None
        bpy.data.objects.remove(ob)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
        return True
    return False
