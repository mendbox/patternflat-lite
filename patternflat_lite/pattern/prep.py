# SPDX-License-Identifier: GPL-3.0-or-later
"""Temp mesh (spec 5.2): triangulate, clean, consistent normals, non-manifold edges as seams, half-thickness
offset. The temp mesh lives on a temp object in a hidden collection so that bpy.ops.uv.* can run on it.
The user's object and mesh are never touched."""
import bmesh
import bpy
import numpy as np

from .. import const


class Prep:
    """ob, me: temp object and mesh (mm, triangles only, offset applied). co_orig: vertex positions before the
    offset. user_seam: bool per edge (seams of the source mesh + non-manifold edges). warnings, counts."""


def _collection():
    name = const.TMP_PREFIX + "_coll"
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    col.hide_render = True
    return col


def link_temp(ob):
    """Link a temp object into the hidden temp collection, and into the Local View of every 3D view that is in
    Local View (finding 5 of the 0.1.0 review: Edit Mode and UV unwrap need the object in the view)."""
    _collection().objects.link(ob)
    wm = bpy.context.window_manager
    for win in (wm.windows if wm else []):
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                sp = area.spaces.active
                if getattr(sp, 'local_view', None) is not None:
                    try:
                        ob.local_view_set(sp, True)
                    except (RuntimeError, TypeError, ValueError):
                        pass


def over_limit_text(n, limit):
    """The text of the "Max faces" refusal (Generate) and warning (Check model)."""
    return ("The model has %d faces; the limit is %d. Press 'Simplify copy' (or add a Decimate modifier); dense "
            "models give hundreds of pieces. Raise 'Max faces' only if you accept a long wait." % (n, limit))


def build(me_mm, thickness_mm=5.0, surface_ref='OUTER', max_faces=const.MAX_FACES_DEFAULT):
    """me_mm: mesh in mm (units.object_mm). Returns a Prep; the caller calls cleanup(prep) in `finally`."""
    P = Prep()
    P.warnings = []
    bm = bmesh.new()
    bm.from_mesh(me_mm)
    # source face / vertex of every element, to map the strain back to the user's faces (spec 5.5)
    lf = bm.faces.layers.int.new('pf_src')
    for f in bm.faces:
        f[lf] = f.index
    lv = bm.verts.layers.int.new('pf_srcv')
    for v in bm.verts:
        v[lv] = v.index
    ngons = sum(1 for f in bm.faces if len(f.verts) > 4)      # quads are normal; only true n-gons are reported
    if ngons:
        P.warnings.append("%d n-gons were triangulated for the calculation." % ngons)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3], quad_method='BEAUTY', ngon_method='BEAUTY')
    nf0 = len(bm.faces)
    bmesh.ops.dissolve_degenerate(bm, dist=1e-6, edges=bm.edges[:])
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
    if len(bm.faces) != nf0:
        P.warnings.append("%d zero-area faces were removed." % abs(nf0 - len(bm.faces)))
    loose_e = [e for e in bm.edges if not e.link_faces]
    if loose_e:
        bmesh.ops.delete(bm, geom=loose_e, context='EDGES')
    loose_v = [v for v in bm.verts if not v.link_faces]
    if loose_v:
        bmesh.ops.delete(bm, geom=loose_v, context='VERTS')
    if len(bm.faces) > max_faces:
        n = len(bm.faces)
        bm.free()
        raise ValueError(over_limit_text(n, max_faces))
    # normals: consistent per shell; on an open shell keep the majority (by area) of the user's direction
    bm.faces.ensure_lookup_table()
    before = [f.normal.copy() for f in bm.faces]
    areas = [f.calc_area() for f in bm.faces]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    seen = set()
    flipped = 0
    turned = 0
    boxes = []                       # bounding boxes of the closed shells
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        shell, stack = [], [f0]
        seen.add(f0.index)
        while stack:
            f = stack.pop()
            shell.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        closed = all(e.is_manifold for f in shell for e in f.edges)
        if closed:
            cs = [v.co for f in shell for v in f.verts]
            boxes.append((tuple(min(c[i] for c in cs) for i in range(3)), tuple(max(c[i] for c in cs) for i in range(3))))
        agree = sum(areas[f.index] * f.normal.dot(before[f.index]) for f in shell)
        if not closed and agree < 0:
            bmesh.ops.reverse_faces(bm, faces=shell)
        n = sum(1 for f in shell if f.normal.dot(before[f.index]) < 0)
        if closed and n * 2 > len(shell):
            turned += n                   # an inside-out closed shell: turned outward as a whole
        else:
            flipped += n
    nested = sum(1 for i, (lo, hi) in enumerate(boxes) for j, (lo2, hi2) in enumerate(boxes) if i != j and
                 all(lo2[k] <= lo[k] and hi[k] <= hi2[k] for k in range(3)))
    if nested:
        P.warnings.append("A closed shell lies inside another (a double wall, e.g. Solidify): every wall becomes its "
                          "own pieces.")
    if flipped:
        P.warnings.append("%d faces had flipped normals and were turned to match the majority." % flipped)
    if turned:
        P.warnings.append("%d faces of a closed shell pointed inward and were turned outward." % turned)
    nm = [e for e in bm.edges if len(e.link_faces) > 2]
    for e in nm:
        e.seam = True
    if nm:
        P.warnings.append("%d non-manifold edges are used as seams." % len(nm))
    if any(not e.is_manifold for e in bm.edges if len(e.link_faces) == 1):
        P.warnings.append("Open mesh: make sure the normals point to the outside (Overlay, Face Orientation: blue = outside).")
    P.n_nonmanifold = len(nm)
    P.ngons = ngons
    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    P.src_face = np.array([f[lf] for f in bm.faces], np.int64)
    P.src_vert = np.array([v[lv] for v in bm.verts], np.int64)
    bm.faces.layers.int.remove(lf)
    bm.verts.layers.int.remove(lv)
    me = bpy.data.meshes.new(const.TMP_PREFIX)
    bm.to_mesh(me)
    bm.free()
    me.update()
    # half-thickness offset
    nv = len(me.vertices)
    co = np.empty(nv * 3)
    me.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    P.co_orig = co.copy()
    sign = {'OUTER': -1.0, 'INNER': 1.0}.get(surface_ref, 0.0)
    h = thickness_mm / 2.0
    if sign and h > 0:
        nf = len(me.polygons)
        fv = np.empty(nf * 3, np.int64)
        me.polygons.foreach_get('vertices', fv)
        fv = fv.reshape(-1, 3)
        fn = np.empty(nf * 3)
        me.polygons.foreach_get('normal', fn)
        fn = fn.reshape(-1, 3)
        nvec = np.zeros((nv, 3))
        for c in range(3):
            a = co[fv[:, c]]
            b = co[fv[:, (c + 1) % 3]] - a
            d = co[fv[:, (c + 2) % 3]] - a
            ang = np.arccos(np.clip(np.einsum('ij,ij->i', b, d) / np.maximum(np.linalg.norm(b, axis=1) * np.linalg.norm(d, axis=1), 1e-30), -1, 1))
            np.add.at(nvec, fv[:, c], fn * ang[:, None])
        nvec /= np.maximum(np.linalg.norm(nvec, axis=1), 1e-30)[:, None]
        cmin = np.ones(nv)
        for c in range(3):
            np.minimum.at(cmin, fv[:, c], np.einsum('ij,ij->i', nvec[fv[:, c]], fn))
        co = co + sign * h * nvec / np.maximum(cmin, 0.5)[:, None]
        me.vertices.foreach_set('co', co.ravel())
        me.update()
    ob = bpy.data.objects.new(const.TMP_PREFIX, me)
    link_temp(ob)
    seam = np.zeros(len(me.edges), bool)
    me.edges.foreach_get('use_seam', seam)
    P.user_seam = seam
    P.ob, P.me = ob, me
    if not me.uv_layers:
        me.uv_layers.new(name="PatternFlat")
    return P


def refine(P, labels, bits, refine_mm, refine_faces):
    """Automatic seams on a coarse mesh (README deviation 18): the temp mesh is split 1 -> 4 triangles (in their
    plane: the surface does not change) while the median edge is longer than refine_mm and the mesh stays within
    refine_faces triangles. Every new face keeps its label and source face, split edges keep their user seam and
    the caller's bits (int per edge), new vertices get no source vertex (-1) and their position before the offset
    by interpolation. -> (labels per face, bits per edge) of the new mesh, or the input when nothing was split."""
    me = P.me
    nf = len(me.polygons)
    el = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get('vertices', el)
    el = el.reshape(-1, 2)
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    elen = np.linalg.norm(co[el[:, 0]] - co[el[:, 1]], axis=1)
    rounds = 0
    m, n = (float(np.median(elen)) if len(elen) else 0.0), nf
    while refine_mm > 0 and m > refine_mm and n * 4 <= refine_faces:
        rounds += 1
        m, n = m / 2, n * 4
    if not rounds:
        return labels, bits
    bm = bmesh.new()
    bm.from_mesh(me)
    fl = bm.faces.layers.int.new('pf_lab')
    fs = bm.faces.layers.int.new('pf_src')
    vs = bm.verts.layers.int.new('pf_srcv')
    vo = bm.verts.layers.float_vector.new('pf_co')
    ek = bm.edges.layers.int.new('pf_e')
    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    for f in bm.faces:
        f[fl] = int(labels[f.index])
        f[fs] = int(P.src_face[f.index])
    for v in bm.verts:
        v[vs] = int(P.src_vert[v.index])
        v[vo] = P.co_orig[v.index]
    for e in bm.edges:
        e[ek] = int(P.user_seam[e.index]) | (2 * int(bits[e.index]))
    for _ in range(rounds):
        nv0 = len(bm.verts)
        new = bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=1, use_grid_fill=True)
        tri = [f for f in bm.faces if len(f.verts) > 3]
        if tri:
            bmesh.ops.triangulate(bm, faces=tri)
        for v in new['geom_inner']:
            if isinstance(v, bmesh.types.BMVert):
                v[vs] = -1
        bm.verts.ensure_lookup_table()
        for v in bm.verts[nv0:]:
            v[vs] = -1
    bm.faces.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    labels = np.array([f[fl] for f in bm.faces], np.int64)
    P.src_face = np.array([f[fs] for f in bm.faces], np.int64)
    P.src_vert = np.array([v[vs] for v in bm.verts], np.int64)
    P.co_orig = np.array([tuple(v[vo]) for v in bm.verts], float)
    e = np.array([x[ek] for x in bm.edges], np.int64)
    for lay in (fl, fs):
        bm.faces.layers.int.remove(lay)
    bm.verts.layers.int.remove(vs)
    bm.verts.layers.float_vector.remove(vo)
    bm.edges.layers.int.remove(ek)
    bm.to_mesh(me)
    bm.free()
    me.update()
    P.user_seam = (e & 1).astype(bool)
    me.edges.foreach_set('use_seam', P.user_seam)
    P.refined = rounds
    return labels, e >> 1


def cleanup(P):
    ob = getattr(P, 'ob', None)
    if ob is not None:
        if bpy.context.object is ob and ob.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        me = ob.data
        bpy.data.objects.remove(ob)
        bpy.data.meshes.remove(me)
    col = bpy.data.collections.get(const.TMP_PREFIX + "_coll")
    if col is not None and not col.objects:
        bpy.data.collections.remove(col)
