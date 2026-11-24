# SPDX-License-Identifier: GPL-3.0-or-later
"""Units and scale (spec 5.1, BedSplit model `object_mm`): the evaluated mesh in world axes, in millimetres."""
import bpy
import numpy as np


class ScaleError(Exception):
    pass


def world_box(context, objects, use_modifiers=True):
    """(lo, hi) of all objects together in world axes (Blender units), evaluated mesh when use_modifiers."""
    dg = context.evaluated_depsgraph_get() if use_modifiers else None
    lo = np.full(3, np.inf)
    hi = np.full(3, -np.inf)
    for ob in objects:
        src = ob.evaluated_get(dg) if dg is not None else ob
        me = src.data
        n = len(me.vertices)
        if not n:
            continue
        co = np.empty(n * 3)
        me.vertices.foreach_get('co', co)
        co = co.reshape(-1, 3)
        M = np.array(ob.matrix_world)
        w = co @ M[:3, :3].T + M[:3, 3]
        lo = np.minimum(lo, w.min(0))
        hi = np.maximum(hi, w.max(0))
    if not np.isfinite(lo).all():
        return np.zeros(3), np.zeros(3)
    return lo, hi


def object_mm(context, ob, use_modifiers=True, use_target_size=False, target_mm=300.0, factor=None):
    """-> (mesh datablock in world axes scaled to mm and moved to start at 0, info dict, warnings list).
    factor: mm per Blender unit given by the caller (Target size of several objects together), else from the
    target size of this object or from the scene units. The caller removes the returned mesh."""
    warnings = []
    if use_modifiers:
        dg = context.evaluated_depsgraph_get()
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    else:
        me = bpy.data.meshes.new_from_object(ob)
    me.transform(ob.matrix_world)
    if ob.matrix_world.determinant() < 0:
        me.flip_normals()
    n = len(me.vertices)
    co = np.empty(n * 3)
    me.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    if not len(me.polygons) or n == 0:
        bpy.data.meshes.remove(me)
        raise ScaleError("The model has no faces.")
    lo, hi = co.min(0), co.max(0)
    longest = float((hi - lo).max())
    if longest <= 0:
        bpy.data.meshes.remove(me)
        raise ScaleError("The model has no size")
    if factor:
        k = factor
    elif use_target_size:
        k = target_mm / longest
    else:
        k = context.scene.unit_settings.scale_length * 1000.0
    co = (co - lo) * k
    me.vertices.foreach_set('co', co.ravel())
    me.update()
    long_mm = longest * k
    if long_mm < 1 or long_mm > 20000:
        bpy.data.meshes.remove(me)
        raise ScaleError("The model is %.0f mm along its longest side: wrong scale? Set Target size." % long_mm)
    if long_mm < 30 or long_mm > 3000:
        warnings.append("The model is %.0f mm along its longest side. Real size is taken from your scene units: "
                        "1 Blender unit = %g mm. If this is wrong, use Target size." % (long_mm, k))
    s = ob.scale
    if max(abs(s[0] - 1), abs(s[1] - 1), abs(s[2] - 1)) > 1e-4:
        w = "Object scale is not applied (%.3g, %.3g, %.3g). The pattern follows what you see in the viewport; " \
            "apply scale (Ctrl+A, Apply Scale) before editing further." % tuple(s)
        if max(s) - min(s) > 1e-4 * max(abs(max(s)), 1e-9):
            w += " Non-uniform scale deforms the shape; the pattern uses the deformed shape."
        warnings.append(w)
    info = dict(mm_per_unit=k, lo=lo.tolist(), longest_mm=long_mm)
    return me, info, warnings
