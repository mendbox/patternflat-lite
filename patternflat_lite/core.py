# SPDX-License-Identifier: GPL-3.0-or-later
"""PatternFlat Lite (generated from PatternFlat by tools/build_lite.py). Orchestrator (spec 5): units -> prep -> seams (+ split rounds for automatic seams) -> flatten + darts ->
outline -> seam pairs -> notches, per object; then numbering, names, labels, pairs, strain colours, layout
preview for all objects together. The result is kept in the module cache (_CACHE) for Export.

The user's object is never changed except its seams (suggest_seams) and the strain colour attribute. Temporary
objects, meshes and the temp collection are removed in `finally`; selection and active object are restored."""
import hashlib
import heapq
import json
import math
import os
import time
import uuid

import bpy
import numpy as np
from mathutils import Vector

from . import const
from .pattern import draw, flatten as FL, geom2d, marks, outline as OL, pdfout, piece as PC, prep as PR
from .pattern import seams as SE, units as U
from .pipeline import uvlab as L

UP = marks.AXES
_CACHE = {}
STAGE = ["idle"]


class PFError(Exception):
    """An error the user can act on: the text goes to the result box as it is."""


def params(preset='FOAM', **over):
    """Every setting of spec 4.2 as a plain dict, plus internal options (prototype knobs)."""
    p = dict(use_modifiers=True, use_target_size=False, target_mm=300.0, max_faces=const.MAX_FACES_DEFAULT,
             preset=preset,
             surface_ref='OUTER', allowance_join='MITER', miter_limit=2.5,
             auto_seams_if_none=True, target_pieces=0, auto_darts=True, max_darts=6,
             notches=True, notch_len_mm=4.0, labels=True, label_pt=8.0, up_axis='Z', pair_mode='MARK',
             detect_pairs=True, layout_mode='PAGES', paper='A4', custom_w_mm=210.0, custom_h_mm=297.0,
             orientation='AUTO', margin_mm=10.0, gap_mm=6.0, tile_overlap_mm=10.0, keep_up=True,
             sheet_width_mm=914.0, calibration='FIRST_ONLY', export_dir='//patternflat_lite/', export_name='',
             export_pdf=True, export_svg=True, overview=True, overview_views={'FRONT', 'RIGHT'}, fill_strain=False,
             build_preview=True,
             # internal
             force_auto_seams=False, auto_over={}, seam_abs_mm=1.0, dart_search=1, split_rounds=18, split_min_faces=2, split_bisect=True,
             split_rounds_wanted=8, split_min_faces_wanted=24, split_wanted_factor=const.SPLIT_WANTED_FACTOR,
             merge_tries=const.MERGE_TRIES, merge_max_tries=const.MERGE_MAX_TRIES, merge_seconds=const.MERGE_SECONDS,
             merge_crease=const.MERGE_CREASE_DEG,
             merge_strip_mm=const.MERGE_STRIP_MM, merge_pre=2.0, detail_mm2=const.DETAIL_MM2,
             smooth_iters=6, smooth_cap=0.6, refine_mm=const.REFINE_MM, refine_faces=const.REFINE_FACES, refine_smooth=3, simplify_mm=const.OUTLINE_SIMPLIFY_MM, unit_factor=None)
    p.update(const.PRESETS.get(preset, const.PRESETS['FOAM']))
    p.update(over)
    return lite_gate(p)


def lite_gate(p):
    """PatternFlat Lite: force the Lite values into a settings dict (in place) and return it. params() calls it, and
    so does every entry point that takes a settings dict (run_iter, _solve_iter, assemble, layout, export,
    export_params, calibration, suggest): a dict that was changed after params() is gated again."""
    p.update(const.LITE_FORCED)
    if p.get('paper') not in const.LITE_PAPERS:
        p['paper'] = 'A4'
    p['target_pieces'] = max(0, min(int(p.get('target_pieces') or 0), const.LITE_MAX_PIECES))
    return p


def _stage(name, frac):
    """One step of a generator run (run_iter): -> (fraction or None, stage name) to yield."""
    STAGE[0] = name
    return frac, name


def _quiet(gen, context, sel0, act0):
    """Wrap a step generator for the modal run (finding 1 of the 0.1.3 review): while it waits between two steps the
    window redraws, so the temp collection is hidden and the user's selection and active object are shown; on the
    next step the temp state is put back exactly as it was."""
    try:
        while True:
            try:
                item = next(gen)
            except StopIteration as st:
                return st.value
            col = bpy.data.collections.get(const.TMP_PREFIX + "_coll")
            vl = context.view_layer
            tmp_sel = [o for o in context.selected_objects]
            tmp_act = vl.objects.active
            _select(context, sel0, act0)
            if col is not None:
                col.hide_viewport = True
            try:
                yield item
            finally:
                if col is not None and col.name in bpy.data.collections:
                    col.hide_viewport = False
                for o in context.selected_objects:
                    o.select_set(False)
                for o in tmp_sel:
                    try:
                        if o.name in vl.objects:
                            o.select_set(True)
                    except ReferenceError:
                        pass
                try:
                    vl.objects.active = tmp_act
                except (ReferenceError, RuntimeError):
                    pass
    finally:
        gen.close()


def _select(context, names, active):
    vl = context.view_layer
    for o in context.selected_objects:
        o.select_set(False)
    for nm in names:
        o = bpy.data.objects.get(nm)
        if o is not None and o.name in vl.objects:
            o.select_set(True)
    if active and bpy.data.objects.get(active) is not None and active in vl.objects:
        vl.objects.active = bpy.data.objects[active]


def _drive(gen, progress=None):
    """Run a step generator to its end; progress(fraction, stage) at every step with a fraction."""
    while True:
        try:
            frac, name = next(gen)
        except StopIteration as st:
            return st.value
        if progress and frac is not None:
            progress(frac, name)


# ---------------------------------------------------------------- one object

def _solve(context, ob, p, progress=None, f0=0.0, f1=1.0):
    """Everything that needs the object's mesh. Returns a plain dict (numpy arrays, no Blender data)."""
    return _drive(_solve_iter(context, ob, p, f0, f1), progress)


def _solve_iter(context, ob, p, f0=0.0, f1=1.0):
    """_solve as a step generator (cancel between steps: the temp data is removed by `finally` on close)."""
    lite_gate(p)          # PatternFlat Lite
    t0 = time.perf_counter()
    tm = {}
    yield _stage("units", f0)
    try:
        me_mm, info, warnings = U.object_mm(context, ob, p['use_modifiers'], p['use_target_size'], p['target_mm'],
                                            p.get('unit_factor'))
    except U.ScaleError as ex:
        raise PFError("%s: %s" % (ob.name, ex))
    if p['use_modifiers'] and any(m.type == 'SOLIDIFY' and m.show_viewport for m in ob.modifiers):
        warnings.append("Solidify modifier: the inner skin, the outer skin and the rim all become pieces. Turn off "
                        "'Use modifiers' or the Solidify modifier for one layer of material.")
    P = None
    try:
        yield _stage("preparing the mesh", f0 + 0.05 * (f1 - f0))
        try:
            P = PR.build(me_mm, p['thickness_mm'], p['surface_ref'], p['max_faces'])
        except ValueError as ex:
            raise PFError("%s: %s" % (ob.name, ex))
        warnings += P.warnings
        nsrc = len(me_mm.polygons)
        src_mat = np.zeros(nsrc, np.int64)
        me_mm.polygons.foreach_get('material_index', src_mat)
        src_area = np.zeros(nsrc)
        me_mm.polygons.foreach_get('area', src_area)
        tm['prep'] = time.perf_counter() - t0
        t = time.perf_counter()
        yield _stage("seams", f0 + 0.1 * (f1 - f0))
        T = L.Topo(P.me)
        cut = P.user_seam.copy()
        n_user = int((cut & (T.ecnt == 2)).sum())
        if p['use_modifiers'] and n_user == 0 and ob.modifiers and any(e.use_seam for e in ob.data.edges):
            warnings.append("Modifiers dropped the seams: turn off 'Use modifiers' or apply them.")
        auto = 0
        auto_used = False
        log = []
        labels = extra = None
        if p['force_auto_seams'] or (n_user == 0 and p['auto_seams_if_none']):
            labels, extra = SE.auto_seams(T, p['target_pieces'], **p['auto_over'])
            log.append("automatic seams: %d charts" % (int(labels.max()) + 1))
            auto_used = True
            a = SE.labels_cut(T, labels) | extra
            auto = int(a.sum())
            cut |= a
        cut |= T.ecnt != 2
        tm['seams'] = time.perf_counter() - t
        t = time.perf_counter()
        # split rounds, automatic seams only (deviation from spec 5.3, see README): a piece still over the
        # limit after its darts, or one whose outline crosses itself, is cut in two by the shared clustering
        # (cluster_hier target=2) and everything is flattened again. User seams are never changed.
        # With "Pieces wanted" the user asked for a count: only pieces over the limit are split, of 24 faces and
        # more, in at most 8 rounds (as before 0.1.4), the worst first, and never past split_wanted_factor x the
        # wanted count. The pieces left over the limit, with a crossing outline or with unequal seam sides are
        # reported as they are.
        wanted = p['target_pieces'] > 0
        rounds = (p['split_rounds_wanted'] if wanted else p['split_rounds']) if auto_used else 0
        min_faces = p['split_min_faces_wanted'] if wanted else p['split_min_faces']
        sn = T.smoothed_normals(6, 40.0) if rounds else None
        splits = merges = 0
        fcache = {}

        def mkcut(lab):
            return P.user_seam | SE.labels_cut(T, lab) | extra | (T.ecnt != 2)
        for rnd in range(rounds + 1):
            yield _stage("flattening (round %d)" % (rnd + 1) if rounds else "flattening",
                         f0 + (0.15 + 0.45 * rnd / max(rounds + 1, 1)) * (f1 - f0))
            F = FL.Flat(P.ob, cut, p['max_strain_pct'], p['max_darts'], p['auto_darts'], log, p['dart_search'],
                        cache=fcache)
            pieces = yield from F.run_iter()
            bad = [pc for pc in pieces if pc['ev'] is None or not F.ok(pc['ev']) or (pc['cross'] and not wanted)]
            if rounds and not bad and not wanted:
                gap = _seam_gaps(T, F.isl, F.pos, F.nxt, _failed(pieces), p['max_strain_pct'], p['seam_abs_mm'])
                bad = [pc for pc in pieces if pc['island'] in gap]
            if rnd == rounds or not bad:
                break
            changed = False
            nxt_label = int(labels.max()) + 1
            room = len(bad)
            if wanted:
                room = int(p['split_wanted_factor'] * p['target_pieces']) - len(pieces)
                bad = sorted(bad, key=lambda pc: -pc['ev']['p95'] if pc['ev'] is not None else -1e9)
            for pc in bad:
                mask = pc['mask']
                if mask.sum() < min_faces:
                    continue
                if room <= 0:
                    break
                room -= 1
                side = SE.bisect(T, sn, mask, cut=cut) if p['split_bisect'] else None
                if side is not None:
                    labels[side] = nxt_label
                    nxt_label += 1
                else:
                    sub = L.cluster_hier(T, sn, w_shape=0.2, target=2, restrict=mask)
                    parts = np.unique(sub[mask]).tolist()
                    if len(parts) < 2:
                        continue
                    for x in parts[1:]:
                        labels[mask & (sub == x)] = nxt_label
                        nxt_label += 1
                changed = True
                splits += 1
            if not changed:
                break
            labels = L.relabel(labels)
            cut = mkcut(labels)
        if rounds:
            log.append("split rounds: %d splits in %d rounds, %d pieces, %d not within the limit, %.1f s" % (
                splits, rnd, len(pieces), len(bad), time.perf_counter() - t))
        if auto_used and p['merge_tries'] and not p['target_pieces'] and len(pieces) > 1:
            # merge rounds (README deviation 20): two neighbouring automatic pieces become one when the union
            # flattens within the limit, so the pieces are as few as the strain limit allows
            yield _stage("joining pieces", f0 + 0.62 * (f1 - f0))
            labels, merges, stop = yield from _merge_pieces(T, F, pieces, P.user_seam | extra, extra, mkcut, p, log)
            if stop:
                warnings.append("Joining pieces stopped at the %s: there are more pieces than the strain limit needs. "
                                "A model with fewer faces (Decimate or Remesh modifier) gives fewer pieces." % stop)
            if merges:
                cut = mkcut(labels)
                detail = F.detail
                F = FL.Flat(P.ob, cut, p['max_strain_pct'], p['max_darts'], p['auto_darts'], log, p['dart_search'],
                            cache=fcache)
                F.detail = detail
                pieces = yield from F.run_iter()
        if auto_used and len(pieces) > const.MANY_PIECES_WARN:
            warnings.append("%d pieces: the model has more detail than a pattern needs. Press 'Simplify copy' for "
                            "fewer pieces, or raise the strain limit." % len(pieces))
        if auto_used:
            auto = int((SE.labels_cut(T, labels) | extra).sum())
            # automatic piece borders follow mesh edges: on a coarse mesh the final pieces are moved to a refined
            # copy, their borders smoothed there and flattened again (README deviation 18)
            if p['refine_mm'] > 0 and all(pc['ev'] is not None for pc in pieces):
                yield _stage("smoothing piece borders", f0 + 0.75 * (f1 - f0))
                hit = yield from _refine_pieces(P, F, pieces, p)
                if hit is not None:
                    F, pieces = hit
        tm['flatten'] = time.perf_counter() - t
        t = time.perf_counter()
        yield _stage("outlines", f0 + 0.8 * (f1 - f0))
        nf_model = T.nf                  # triangles of the model (before a refined copy replaced F)
        T = F.T
        chains = OL.seam_chains(T, F.nxt, F.isl, F.cut, F.dart, F.pos)
        # cut lines: automatic seam and dart chains smoothed on both sides alike, user seams never (finding 1 of
        # the 0.1.0 review); chains next to a piece that could not be flattened are left as they are
        failed_isl = {int(F.isl[np.nonzero(pc['mask'])[0][0]]) for pc in pieces if pc['ev'] is None}
        frozen = [bool(P.user_seam[ch['edges']].any()) or bool(set(ch['pieces']) & failed_isl) for ch in chains]
        cpos, n_smooth = PC.smooth_chains(T, F.nxt, F.pos, F.uvid, chains, frozen, p['smooth_iters'], p['smooth_cap'])
        # a piece whose outline crosses itself only on the smoothed lines (a thin strip) keeps its lines as flattened
        hurt = set()
        for pc in pieces:
            if pc['ev'] is not None and not pc.get('cross') and any(not fz and pc['island'] in ch['pieces']
                                                                      for ch, fz in zip(chains, frozen)):
                rings = OL.rings(T, F.nxt, pc['mask'], cpos, F.uvid, F.cut, F.dart)
                if geom2d.self_intersections([r['pts'] for r in rings]):
                    hurt.add(pc['island'])
        if hurt:
            frozen = [fz or bool(set(ch['pieces']) & hurt) for ch, fz in zip(chains, frozen)]
            cpos, n_smooth = PC.smooth_chains(T, F.nxt, F.pos, F.uvid, chains, frozen, p['smooth_iters'],
                                              p['smooth_cap'])
        for ch, fz in zip(chains, frozen):
            ch['LA'], ch['LB'] = PC.chain_lengths(T, F.nxt, cpos, ch)
            ch['user'] = bool(P.user_seam[ch['edges']].any())
        out = []
        e_face = np.zeros(T.nf)
        s_face = np.zeros(T.nf)
        for k, pc in enumerate(pieces):
            ev = pc['ev']
            d = dict(local=k, mask=pc['mask'], faces=int(pc['mask'].sum()), darts=pc['darts'], note=pc.get('note', ''),
                     island=pc['island'])
            if ev is None:
                d.update(status='FAILED')
                out.append(d)
                continue
            rings = OL.rings(T, F.nxt, pc['mask'], cpos, F.uvid, F.cut, F.dart)
            cross = geom2d.self_intersections([r['pts'] for r in rings])
            status = 'OK' if F.ok(ev) else 'OVER'
            if cross:
                status = 'OVERLAP'
            tris = cpos[T.ls[ev['tp']][:, None] + np.arange(3)]
            e_face[ev['tp']] = ev['e'] * 100
            s_face[ev['tp']] = ev['sgn']
            d.update(status=status, detail=float(T.fa[pc['mask'] & F.detail].sum()), strain_p95=float(ev['p95']), strain_max=float(ev['pmax']), method=ev['method'],
                     scale_gap_pct=float(ev['scale_gap']), rings=rings, crossings=len(cross),
                     tris=tris.tolist(), tri_e=(ev['e'] * 100).tolist(), tri_sgn=ev['sgn'].tolist())
            out.append(d)
        for ch in chains:
            ch['notch_param'] = PC.notch_params(T, ch, p['notch_spacing_mm'])
        k = info['mm_per_unit']
        lo = np.asarray(info['lo']) * k
        S = dict(name=ob.name, ob_name=ob.name, T=T, nxt=F.nxt, pos=cpos, isl=F.isl, cut=F.cut, dart=F.dart,
                 pieces=out, chains=chains, co_world=P.co_orig + lo, tri_v=T.lv.reshape(-1, 3).copy(),
                 src_face=P.src_face, src_vert=P.src_vert, nsrc=nsrc, src_mat=src_mat, src_area=src_area, e_face=e_face, s_face=s_face,
                 fa=T.fa.copy(), warnings=warnings, info=info, user_seams=n_user, auto_seams=auto, auto_used=auto_used,
                 splits=splits, merges=merges, log=log, faces=nf_model, mats=[s.material.name if s.material else "" for s in ob.material_slots],
                 base_faces=len(ob.data.polygons), seconds=tm, smoothed=n_smooth)
        tm['outline'] = time.perf_counter() - t
        return S
    finally:
        bpy.data.meshes.remove(me_mm)
        if P is not None:
            PR.cleanup(P)


def _seam_gaps(T, isl, pos, nxt, skip, lim, abs_mm, only=None, edges=None):
    """Pieces (isl: piece per face) that draw their border along one neighbour longer or shorter than the neighbour
    does, by more than the limit (% of the 3D length) and by more than abs_mm: of the two, the one whose side is
    further from the 3D length (the strained one). The seam check of spec 5.8 would set both OVER. skip: pieces
    without positions (not flattened). only: look at the borders of this piece alone. edges: look at these edges
    alone (indices). -> set of piece ids."""
    off = np.zeros(int(isl.max()) + 2, bool)
    off[list(skip)] = True
    a, b = isl[T.pf0], isl[T.pf1]
    k = (a != b) & ~off[a] & ~off[b]
    if only is not None:
        k &= (a == only) | (b == only)
    if edges is not None:
        sel = np.zeros(T.ne, bool)
        sel[edges] = True
        k &= sel[T.pe]
    if not k.any():
        return set()
    a, b, l0, l1, l3 = a[k], b[k], T.pl0[k], T.pl1[k], T.plen[k]
    d0 = np.linalg.norm(pos[nxt[l0]] - pos[l0], axis=1)
    d1 = np.linalg.norm(pos[nxt[l1]] - pos[l1], axis=1)
    sw = a > b
    a, b, d0, d1 = np.where(sw, b, a), np.where(sw, a, b), np.where(sw, d1, d0), np.where(sw, d0, d1)
    pair, inv = np.unique(np.stack((a, b), 1), axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    L3 = np.bincount(inv, weights=l3)
    LA = np.bincount(inv, weights=d0)
    LB = np.bincount(inv, weights=d1)
    diff = np.abs(LA - LB)
    hit = (diff > abs_mm) & (diff / np.maximum(L3, 1e-9) * 100 > lim)
    worse = np.where(np.abs(LA - L3) >= np.abs(LB - L3), pair[:, 0], pair[:, 1])
    return set(worse[hit].tolist())


def _failed(pieces):
    return [pc['island'] for pc in pieces if pc['ev'] is None]


def _shortest_border(T, lab, x, y, fixed):
    """The common border of the pieces x and y in connected runs of edges: -> the edges of the shortest run when
    there are two or more runs (the pieces close a tube), else None."""
    a, b = lab[T.pf0], lab[T.pf1]
    E = T.pe[(((a == x) & (b == y)) | ((a == y) & (b == x))) & ~fixed[T.pe]]
    if len(E) < 2:
        return None
    root = {}

    def find(v):
        while root.setdefault(v, v) != v:
            root[v] = root[root[v]]
            v = root[v]
        return v
    ev = T.ev[E].tolist()
    for u, v in ev:
        root[find(u)] = find(v)
    runs = {}
    for e, (u, v) in zip(E.tolist(), ev):
        runs.setdefault(find(u), []).append(e)
    if len(runs) < 2:
        return None
    return np.array(min(runs.values(), key=lambda r: float(T.elen[r].sum())))


def _merge_pieces(T, F, pieces, fixed, inner, mkcut, p, log):
    """Step generator: merge rounds of the automatic pieces (README deviation 20). Pairs of neighbouring pieces are
    tried from the flattest union on (area-weighted normals; a long common border first among equals): the union
    is flattened as one island (flatten.Flat.trial: solvers, unfold, projection, darts) and kept when it is within
    the limit and its outline does not cross itself. A pair whose common border is mostly a sharp crease
    (merge_crease degrees) stays two pieces: foam is cut and glued there, not folded. A pair that failed is tried
    again only after one of the two grew. A strip narrower than merge_strip_mm is joined across a crease too, and a
    crumb under detail_mm2 is left out of the strain judgment of the union, as long as all the crumbs of the union
    together stay under a quarter of its area. Two pieces that close a tube are joined with the shortest of their
    common borders left as a seam inside the piece (set in `inner`, bool per edge, which mkcut reads) when the two
    sides of that seam are drawn equally long (_seam_gaps rule). `fixed`: bool per edge, cuts that stay (user
    seams, cuts inside hard-surface charts). A pair is tried at most twice; at most merge_tries x pieces + 50 and
    merge_max_tries tries are made, and no try starts after merge_seconds (every try flattens a union and does some
    work on the whole mesh: a large sculpt would run for minutes). The pieces not tried stay as they are.
    -> (labels = piece per face, merges, the cap that stopped the rounds or "")."""
    t0 = time.perf_counter()
    lab = F.isl.astype(np.int64)
    skip = set(_failed(pieces))
    n = int(lab.max()) + 1
    A = np.bincount(lab, weights=T.fa, minlength=n).tolist()
    D = np.bincount(lab, weights=T.fa * F.detail, minlength=n).tolist()      # crumb area inside each piece
    kof = {pc['island']: pc.get('key') for pc in pieces}                         # cache entry of each piece
    N = np.zeros((n, 3))
    np.add.at(N, lab, T.fn * T.fa[:, None])
    N = N.tolist()
    a, b = lab[T.pf0], lab[T.pf1]
    k = (a != b) & ~fixed[T.pe]
    sharp = T.pcos[k] < math.cos(math.radians(p['merge_crease']))
    adj = {}
    per = np.bincount(lab[T.lp], weights=np.where(F.cut[T.le] & ~F.dart[T.le], T.elen[T.le], 0.0),
                      minlength=n).tolist()
    for x, y, l, sh in zip(a[k].tolist(), b[k].tolist(), T.plen[k].tolist(), sharp.tolist()):
        e = adj.setdefault(x, {}).get(y)
        if e is None:
            e = adj[x][y] = adj.setdefault(y, {})[x] = [0.0, 0.0, 0]
        e[0] += l
        e[1] += l * sh
    ver = [0] * n

    def key(x, y):
        m = [N[x][i] + N[y][i] for i in range(3)]
        r = math.sqrt(m[0] * m[0] + m[1] * m[1] + m[2] * m[2]) / max(A[x] + A[y], 1e-30)
        e = adj[x][y]
        return (1.0 - r) - 0.1 * e[0] / max(min(per[x], per[y]), 1e-30)

    def allowed(x, y):
        e = adj[x][y]
        width = 2 * min(A[x] / max(per[x], 1e-30), A[y] / max(per[y], 1e-30))
        return e[1] <= 0.5 * e[0] or width < p['merge_strip_mm']
    heap = [(key(x, y), x, y, 0, 0) for x in adj for y in adj[x] if x < y and allowed(x, y)]
    heapq.heapify(heap)
    tries = merges = 0
    budget = min(int(p['merge_tries'] * len(adj)) + 50, p['merge_max_tries'])
    lim, gap_mm = p['max_strain_pct'], p['seam_abs_mm']
    stop = ""

    def attempt(x, y, lab2, cut2, crumb, keep=None):
        """The union as one piece: within the limit, no crossing outline, and no seam of it with sides that differ
        by more than the limit, the seam `keep` inside it included (its two sides are the old pieces x and y). The
        faces `crumb` are flattened with the union but left out of its strain judgment (Flat.detail).
        -> cache key of the union, or None."""
        if crumb is not None:
            was = F.detail[crumb]
            F.detail[crumb] = True
        good, undo, k = F.trial(lab2 == x, cut2, p['merge_pre'])
        if good and _seam_gaps(T, lab2, F.pos, F.nxt, skip - {x, y}, lim, gap_mm, only=x):
            good = False
        if good and keep is not None and _seam_gaps(T, lab, F.pos, F.nxt, skip - {x, y}, lim, gap_mm, edges=keep):
            good = False
        if not good:
            undo()
            if crumb is not None:
                F.detail[crumb] = was
        return k if good else None
    while heap:
        if tries >= budget:
            stop = "tries cap"
            break
        if time.perf_counter() - t0 > p['merge_seconds']:
            stop = "time cap %g s" % p['merge_seconds']
            break
        _, x, y, vx, vy = heapq.heappop(heap)
        if ver[x] != vx or ver[y] != vy:
            continue
        tries += 1
        lab2 = np.where(lab == y, x, lab)
        cut2 = mkcut(lab2)
        # a crumb (the smaller piece, under detail_mm2) is left out of the strain judgment only while the crumbs
        # of the union, the ones taken in before included, stay under a quarter of its area
        c, o = (x, y) if A[x] < A[y] else (y, x)
        crumb = (lab == c) if A[c] < p['detail_mm2'] and D[o] + A[c] < 0.25 * (A[x] + A[y]) else None
        good = attempt(x, y, lab2, cut2, crumb)
        yield None, "joining pieces"
        if not good:
            # two halves of a tube (a bracer, a horn): joined along all their common borders but the shortest one,
            # which stays a seam inside the piece
            keep = _shortest_border(T, lab, x, y, fixed)
            if keep is not None:
                tries += 1
                cut2[keep] = True
                good = attempt(x, y, lab2, cut2, crumb, keep)
                yield None, "joining pieces"
                if good:
                    inner[keep] = True
            if not good:
                adj[x][y][2] += 1
                continue
        for z in (x, y):                    # the results of the two pieces are not needed again (memory)
            F.cache.pop(kof.pop(z, None), None)
        kof[x] = good
        skip -= {x, y}
        merges += 1
        lab = lab2
        D[x] = D[o] + A[c] if crumb is not None else D[x] + D[y]
        A[x] += A[y]
        N[x] = [N[x][i] + N[y][i] for i in range(3)]
        per[x] += per[y] - 2 * adj[x][y][0]
        del adj[x][y]
        for z, e in adj.pop(y).items():
            if z == x:
                continue
            del adj[z][y]
            ex = adj[x].get(z)
            if ex is None:
                adj[x][z] = adj[z][x] = e
            else:
                ex[0] += e[0]
                ex[1] += e[1]
                ex[2] = max(ex[2], e[2])
        ver[x] += 1
        ver[y] = -1
        for z in adj[x]:
            if allowed(x, z) and adj[x][z][2] < 2:          # a pair that failed twice is not tried again
                heapq.heappush(heap, (key(x, z), min(x, z), max(x, z), ver[min(x, z)], ver[max(x, z)]))
    log.append("merge rounds: %d of %d tries joined, %.1f s%s" % (
        merges, tries, time.perf_counter() - t0, ", stopped at the %s" % stop if stop else ""))
    return L.relabel(lab), merges, stop


def _refine_pieces(P, F, pieces, p):
    """Step generator. The final automatic pieces (same pieces, darts and cuts) on the temp mesh refined by
    prep.refine, their borders smoothed (uvlab.smooth_boundaries) and flattened again without new darts or splits.
    -> (Flat, pieces), or None (and P as it was) when nothing was refined or a piece got worse: not OK any more,
    crossing outline, lost, split or merged."""
    T = F.T
    k = F.isl[T.pf0] == F.isl[T.pf1]
    inner = np.zeros(T.ne, bool)
    inner[T.pe[k]] = True
    inner &= F.cut & (T.ecnt == 2)                  # cuts inside a piece: darts and hard-surface cuts
    bits = inner.astype(np.int64) | (2 * (F.dart & inner))
    keep = (P.src_face, P.src_vert, P.co_orig, P.user_seam, getattr(P, 'refined', 0))
    # the cap is refine_faces alone: Max faces limits the model, not this temp copy (0.1.5: a lower Max faces
    # default must not change the borders of a model that is within it)
    lab, bits2 = PR.refine(P, F.isl.astype(np.int64) * 2 + F.detail, bits, p['refine_mm'], p['refine_faces'])
    if len(lab) == T.nf:
        return None
    detail2, lab = (lab % 2).astype(bool), lab // 2

    def undo(why):
        P.src_face, P.src_vert, P.co_orig, P.user_seam, P.refined = keep
        F.log.append("refined borders not used: " + why)
        return None
    T2 = L.Topo(P.me)
    lab0 = lab
    lab, _ = L.smooth_boundaries(T2, lab, p['refine_smooth'])
    # faces at a dart or another cut inside a piece keep their piece: a dart that loses its faces does not open
    near = np.zeros(T2.nv, bool)
    near[T2.ev[(bits2 & 1) > 0].ravel()] = True
    hold = np.zeros(T2.nf, bool)
    np.logical_or.at(hold, T2.lp, near[T2.lv])
    # crumb faces (Flat.detail) keep their piece too: they are left out of the strain judgment of the piece that
    # took them in, and must not carry that to a neighbour
    lab = np.where(hold | detail2, lab0, lab)
    inner2 = (bits2 & 1) > 0
    old = {int(F.isl[np.nonzero(pc['mask'])[0][0]]): pc for pc in pieces}
    was_ok = {x: F.ok(pc['ev']) for x, pc in old.items()}
    gap0 = _seam_gaps(T, F.isl, F.pos, F.nxt, _failed(pieces), p['max_strain_pct'], p['seam_abs_mm'])    # seam sides that differ already
    cache = {}                                      # islands that did not change are not flattened again
    for rnd in range(5):
        cut2 = P.user_seam | SE.labels_cut(T2, lab) | inner2 | (T2.ecnt != 2)
        F2 = FL.Flat(P.ob, cut2, p['max_strain_pct'], 0, False, [], p['dart_search'], cache=cache)
        F2.detail = detail2
        F2.dart = (bits2 & 2) > 0
        pieces2 = yield from F2.run_iter()
        owner = [int(np.bincount(lab[pc['mask']]).argmax()) for pc in pieces2]
        same = sorted(owner) == sorted(old) and all(pc['ev'] is not None for pc in pieces2)
        if not same:
            if (lab == lab0).all() or rnd == 4:
                return undo("%d pieces instead of %d, or one failed" % (len(pieces2), len(pieces)))
            lab = lab0          # the smoothing split, merged or lost a piece: borders of the refined mesh as they are
            continue
        # a piece the smoothing pushed over the limit or into a crossing outline gets its own borders back
        worse = []
        gap = _seam_gaps(T2, F2.isl, F2.pos, F2.nxt, _failed(pieces2), p['max_strain_pct'], p['seam_abs_mm'])
        for x, pc in zip(owner, pieces2):
            rings = OL.rings(T2, F2.nxt, pc['mask'], F2.pos, F2.uvid, F2.cut, F2.dart)
            if (was_ok[x] and not F2.ok(pc['ev'])) or geom2d.self_intersections([r['pts'] for r in rings]) or \
                    (pc['island'] in gap and x not in gap0):
                worse.append(x)
        if not worse:
            break
        if (lab == lab0).all() or rnd == 4:
            return undo("pieces %s over the limit or crossing" % ", ".join(str(x + 1) for x in worse))
        back = np.isin(lab0, worse) | np.isin(lab, worse)
        lab = np.where(back, lab0, lab)
    for x, pc in zip(owner, pieces2):
        pc['darts'], pc['note'] = old[x]['darts'], old[x]['note']
    return F2, pieces2


# ---------------------------------------------------------------- all objects

def mesh_objects(context):
    """Selected meshes (active first), and the names of selected non-meshes."""
    sel = list(context.selected_objects)
    act = context.view_layer.objects.active
    if act is not None and act not in sel and act.type == 'MESH':
        sel.insert(0, act)
    meshes = [o for o in sel if o.type == 'MESH' and o.name != const.LAYOUT_NAME]
    if act in meshes:
        meshes.remove(act)
        meshes.insert(0, act)
    return meshes, [o.name for o in sel if o.type != 'MESH']


def run(context, objects, p, progress=None):
    """Generate pattern (spec 4.3 patternflat.generate). Raises PFError for user errors. Nothing of the user's data
    is changed before every step that can fail has run (strain colours and the preview come last)."""
    return _drive(run_iter(context, objects, p), progress)


def run_iter(context, objects, p, quiet=False):
    """run() as a step generator: yields (fraction or None, stage) between stages and pieces, returns the result.
    Closing it (Generate cancelled with Esc) removes the temp data and restores the selection; the user's data is
    not changed before the last step. quiet=True (modal run): temp data hidden between steps (_quiet)."""
    lite_gate(p)          # PatternFlat Lite
    t0 = time.perf_counter()
    clear_cache(context)                 # a failed run must not leave an older result for Export
    if not objects:
        raise PFError("Select a mesh object in Object Mode.")
    if len(objects) > const.MAX_OBJECTS:
        raise PFError("Select at most %d objects." % const.MAX_OBJECTS)
    for ob in objects:
        if not len(ob.data.polygons):
            raise PFError("The model has no faces." if len(objects) == 1 else "%s: the model has no faces." % ob.name)
    p = dict(p)
    lo, hi = U.world_box(context, objects, p['use_modifiers'])
    longest = float((hi - lo).max())
    if p['use_target_size']:
        # one factor for all objects (their combined size is the target), so a helmet and its visor keep their
        # proportions (finding 3 of the 0.1.0 review)
        if longest <= 0:
            raise PFError("The model has no size")
        p['unit_factor'] = p['target_mm'] / longest
    vl = context.view_layer
    sel0 = [o.name for o in context.selected_objects]
    act0 = vl.objects.active.name if vl.objects.active else None
    sols = []
    try:
        n = len(objects)
        for i, ob in enumerate(objects):
            step = _solve_iter(context, ob, p, 0.9 * i / n, 0.9 * (i + 1) / n)
            sols.append((yield from (_quiet(step, context, sel0, act0) if quiet else step)))
    finally:
        _select(context, sel0, act0)
    yield _stage("pieces and labels", 0.9)
    res = assemble(context, objects, sols, p, longest_mm=longest * sols[0]['info']['mm_per_unit'])
    res['seconds'] = round(time.perf_counter() - t0, 2)
    STAGE[0] = "idle"
    return res


def assemble(context, objects, sols, p, longest_mm=None):
    lite_gate(p)          # PatternFlat Lite
    lim = p['max_strain_pct']
    warnings, messages = [], []
    for S in sols:
        pre = "" if len(sols) == 1 else S['name'] + ": "
        warnings += [pre + w for w in S['warnings']]
    # numbering (spec 5.10)
    allp = []
    for oi, S in enumerate(sols):
        T = S['T']
        for d in S['pieces']:
            if d['status'] == 'FAILED':
                continue
            faces = np.nonzero(d['mask'])[0]
            c3 = S['co_world'][S['tri_v'][faces]].mean(1)
            w = S['fa'][faces]
            cen = tuple((c3 * w[:, None]).sum(0) / max(w.sum(), 1e-30))
            mat = None
            if len([m for m in S['mats'] if m]) >= 2:
                src = S['src_face'][faces]
                acc = np.bincount(S['src_mat'][src], weights=w, minlength=len(S['mats']))
                mi = int(np.argmax(acc))
                mat = S['mats'][mi] if mi < len(S['mats']) else None
            allp.append(dict(oi=oi, d=d, obj=S['name'], c=cen, mat=mat))
    failed = sum(1 for S in sols for d in S['pieces'] if d['status'] == 'FAILED')
    if not allp:
        raise PFError("No piece could be flattened. Check seams and normals.")
    for oi, S in enumerate(sols):
        n_ob = sum(1 for x in allp if x['oi'] == oi)
        if n_ob > const.LITE_MAX_PIECES:
            raise PFError("%sthe pattern needs %d pieces at the %g %% strain limit. PatternFlat Lite makes up to %d pieces "
                          "per model: raise the Strain limit, or get the full version (any number of pieces, darts)."
                          % ((S['name'] + ": ") if len(sols) > 1 else "", n_ob, lim, const.LITE_MAX_PIECES))
    order = marks.order([(x['obj'], x['c']) for x in allp], p['up_axis'])
    allp = [allp[i] for i in order]
    names = marks.names([x['obj'] for x in allp], [x['mat'] for x in allp])
    for gid, (x, nm) in enumerate(zip(allp, names), 1):
        x['d']['id'] = gid
        x['d']['name'] = nm
    if failed:
        warnings.append("%d piece%s could not be flattened and %s left out" % (failed, "" if failed == 1 else "s",
                                                                              "is" if failed == 1 else "are"))
    # seam labels (spec 5.8): by the first of their pieces, then along it
    allc = []
    for oi, S in enumerate(sols):
        by_island = {d['island']: d for d in S['pieces'] if d['status'] != 'FAILED'}
        S['by_island'] = by_island
        for ci, ch in enumerate(S['chains']):
            ids = [by_island[x]['id'] for x in ch['pieces'] if x in by_island]
            if not ids:
                continue
            allc.append((min(ids), int(ch['verts'][0]), oi, ci, ids))
    allc.sort()
    for S in sols:
        S['labels'] = [""] * len(S['chains'])
    for i, (_, _, oi, ci, ids) in enumerate(allc):
        sols[oi]['labels'][ci] = "%s%d" % (chr(65 + i % 26), i // 26 + 1)
    # export pieces: the drawn lines
    exports = []
    for x in allp:
        S, d = sols[x['oi']], x['d']
        ex = PC.build(S['T'], S['nxt'], S['pos'], d, d['rings'], S['chains'], S['labels'], p)
        ex['up'] = PC.up_angle(S['T'], S['pos'], np.nonzero(d['mask'])[0], UP[p['up_axis']])
        if ex['up'] is None:          # spec 5.10: no up direction (a flat plate) -> long axis of the min-area box
            ex['up'] = -geom2d.min_area_rect_angle(ex['rings'][0]['pts'])
        ex.update(name=d['name'], obj=S['name'], tris=d['tris'], tri_e=d['tri_e'], tri_sgn=d['tri_sgn'], oi=x['oi'])
        exports.append(ex)
    # seam sides (spec 5.8), measured on the drawn lines of both sides
    drawn = {}
    for ex in exports:
        for (ci, side), L in ex.pop('run_len').items():
            drawn[(ex['oi'], ci, side)] = drawn.get((ex['oi'], ci, side), 0.0) + L
    seams_out = []
    for i, (_, _, oi, ci, ids) in enumerate(allc):
        S = sols[oi]
        ch = S['chains'][ci]
        lab = S['labels'][ci]
        LA, LB = drawn.get((oi, ci, 0)), drawn.get((oi, ci, 1))
        whole = all(x in S['by_island'] for x in ch['pieces']) and LA is not None and LB is not None
        if not whole:
            # the other side belongs to a piece that could not be flattened: nothing to compare (finding 20)
            seams_out.append(dict(label=lab, pieces=ids, dart=ch['dart'], L3=ch['L3'], LA=LA or 0.0, LB=LB or 0.0,
                                  diff_mm=0.0, diff_pct=0.0, n_notches=len(ch['notch_param']), ease=False,
                                  one_side=True))
            continue
        diff = abs(LA - LB)
        rel = diff / max(ch['L3'], 1e-9) * 100
        s = dict(label=lab, pieces=ids, dart=ch['dart'], L3=ch['L3'], LA=LA, LB=LB, diff_mm=diff,
                 diff_pct=rel, n_notches=2 * len(ch['notch_param']), ease=diff > 1.0 and rel > 1.0)
        if s['ease']:
            warnings.append("seam %s: sides differ by %.1f mm (ease in between notches)" % (lab, diff))
        if rel > lim and diff > p['seam_abs_mm']:
            for x in ch['pieces']:
                d = S['by_island'].get(x)
                if d is not None and d['status'] == 'OK':
                    d['status'] = 'OVER'
                    d['over_by_seam'] = lab
        seams_out.append(s)
    for x, ex in zip(allp, exports):
        d = x['d']
        ex['status'] = d['status']
        if d['scale_gap_pct'] > lim:
            warnings.append("piece %d: boundary and area scale disagree by %.1f %%" % (d['id'], d['scale_gap_pct']))
        if d['status'] == 'OVER':
            if d.get('over_by_seam'):
                warnings.append("piece %d: seam %s sides differ by more than the %.1f %% limit, add a seam here"
                                % (d['id'], d['over_by_seam'], lim))
            else:
                warnings.append("piece %d: strain %.1f %% over the %.1f %% limit after %d darts, add a seam here"
                                % (d['id'], d['strain_p95'], lim, d['darts']))
        if d['status'] == 'OVERLAP':
            warnings.append("piece %d overlaps itself: add a seam" % d['id'])
        if d['status'] == 'OK' and d.get('detail'):
            warnings.append("piece %d: small detail (%.0f mm2) is not followed by the pattern and is left out of "
                            "its strain check (see the strain colours)" % (d['id'], d['detail']))
    pairs = marks.pairs({ex['id']: [r['pts'] for r in ex['rings']] for ex in exports}) if p['detect_pairs'] else {}
    # overview model (spec 6.4)
    model = dict(verts=[], tris=[], piece=[], seams=[], creases=[])
    for S in sols:
        base = len(model['verts'])
        model['verts'] += [tuple(v) for v in S['co_world'].tolist()]
        T = S['T']
        pid = np.zeros(T.nf, np.int64)
        for d in S['pieces']:
            if d['status'] != 'FAILED':
                pid[d['mask']] = d['id']
        model['tris'] += [(a + base, b + base, c + base) for a, b, c in S['tri_v'].tolist()]
        model['piece'] += pid.tolist()
        seam_e = np.nonzero((S['cut'] & ~S['dart']) | (T.ecnt == 1))[0]
        model['seams'] += [(int(a) + base, int(b) + base) for a, b in T.ev[seam_e].tolist()]
        man = T.ecnt == 2
        k = np.nonzero(man[T.pe])[0] if hasattr(T, 'pe') else []
        if len(k):
            n0, n1 = T.fn[T.pf0[k]], T.fn[T.pf1[k]]
            crease = np.einsum('ij,ij->i', n0, n1) < math.cos(math.radians(35))
            ce = T.pe[k][crease]
            ce = ce[~S['cut'][ce]]
            model['creases'] += [(int(a) + base, int(b) + base) for a, b in T.ev[ce].tolist()]
    name = p['export_name'] or (objects[0].name if objects else "pattern")
    k_unit = sols[0]['info']['mm_per_unit']
    res = dict(ok=True, messages=messages, warnings=warnings, name=name, exports=exports, seams=seams_out,
               pairs=pairs, model=model, params_used=_jsonable(p), objects=[o.name for o in objects],
               mm_per_unit=k_unit, auto_seams=sum(S['auto_seams'] for S in sols),
               user_seams=sum(S['user_seams'] for S in sols), splits=sum(S['splits'] for S in sols),
               darts_total=int(sum(d['darts'] for S in sols for d in S['pieces'])),
               info=[S['info'] for S in sols], faces=sum(S['faces'] for S in sols),
               stage_seconds=[S['seconds'] for S in sols],
               longest_mm=longest_mm if longest_mm is not None else max(S['info']['longest_mm'] for S in sols))
    # layout (for the sheet count): may fail, so it runs before anything of the scene is changed (finding 8)
    pages, lw = layout(res, p)
    res['warnings'] += lw
    res['sheets'] = sum(1 for pg in pages if pg['kind'] in ('sheet', 'tile', 'plotter'))
    res['tiles'] = sum(1 for pg in pages if pg['kind'] == 'tile')
    res['pages'] = len(pages)
    # PatternFlat Lite: no strain colours on the model and no layout preview (full version)
    worst = max(d['strain_p95'] for x in allp for d in [x['d']])
    res['worst_strain_pct'] = round(worst, 2)
    res['pieces'] = [dict(id=ex['id'], name=ex['name'], w_mm=round(_wh(ex)[0], 1), h_mm=round(_wh(ex)[1], 1),
                          strain_p95=round(ex['strain_p95'], 2), strain_max=round(ex['strain_max'], 2),
                          darts=ex['darts'], status=ex['status'],
                          twin=(pairs.get(ex['id']) or {}).get('twin')) for ex in exports]
    nover = sum(1 for x in res['pieces'] if x['status'] != 'OK')
    head = "%d piece%s, %d sheet%s, worst strain %.1f %%" % (
        len(exports), "" if len(exports) == 1 else "s", res['sheets'], "" if res['sheets'] == 1 else "s", worst)
    if nover:
        head += ", %d over the limit" % nover
    res['head'] = head
    msg = []
    if res['auto_seams']:
        msg.append("auto seams: %d edges%s" % (res['auto_seams'], (", %d split%s" % (res['splits'], "" if res['splits'] == 1 else "s")) if res['splits'] else ""))
    if res['darts_total']:
        msg.append("darts: %d" % res['darts_total'])
    res['messages'] = msg
    # the result belongs to this Generate: the scene keeps its token in the same undo step, so an undone Generate
    # hides the result and a redo brings it back, while unrelated undo steps keep it (finding 22)
    res['token'] = uuid.uuid4().hex
    context.scene[TOKEN] = res['token']
    res['mesh_keys'] = {o.name: mesh_key(context, o, p['use_modifiers']) for o in objects}
    _CACHE[_key(context)] = res
    return res


TOKEN = "patternflat_lite_token"
# settings that shape the geometry at Generate; Export draws with the values of the last Generate (finding 4)
GEN_KEYS = ('use_modifiers', 'use_target_size', 'target_mm', 'max_faces', 'thickness_mm', 'surface_ref',
            'max_strain_pct', 'auto_seams_if_none', 'target_pieces', 'auto_darts', 'max_darts', 'notch_spacing_mm',
            'up_axis', 'detect_pairs')
GEN_NAMES = dict(use_modifiers="Use modifiers", use_target_size="Target size", target_mm="Longest side",
                 max_faces="Max faces", thickness_mm="Thickness", surface_ref="Model surface",
                 max_strain_pct="Strain limit", auto_seams_if_none="Automatic seams", target_pieces="Pieces wanted",
                 auto_darts="Automatic darts", max_darts="Max darts", notch_spacing_mm="Notch spacing",
                 up_axis="Up axis", detect_pairs="Detect pairs")


def mesh_key(context, ob, use_modifiers=True):
    """Fingerprint of what Generate read from an object: evaluated vertex positions, faces, seams of the base mesh,
    rotation and scale of the object."""
    h = hashlib.sha1()
    try:
        src = ob.evaluated_get(context.evaluated_depsgraph_get()) if use_modifiers else ob
        me = src.data
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get('co', co)
        h.update(co.tobytes())
        fv = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get('vertex_index', fv)
        h.update(fv.tobytes())
        sm = np.zeros(len(ob.data.edges), bool)
        ob.data.edges.foreach_get('use_seam', sm)
        h.update(sm.tobytes())
        h.update(np.array([list(r)[:3] for r in ob.matrix_world.to_3x3()], np.float32).tobytes())
    except (AttributeError, ReferenceError):
        return None
    return h.hexdigest()


def export_params(context, res, p):
    """Export settings for a cached result: the generate-time values of GEN_KEYS (the geometry was made with them),
    everything else as set now. -> (params, warnings, error or None). The error says that the model changed."""
    used = res.get('params_used', {})
    q = dict(p)
    changed = []
    for k in GEN_KEYS:
        if k in used:
            if q.get(k) != used[k]:
                changed.append(GEN_NAMES.get(k, k))
            q[k] = used[k]
    pr = used.get('preset', q.get('preset'))
    if pr in const.PRESETS and any(abs(q[k] - const.PRESETS[pr][k]) > 1e-6 for k in ('allowance_mm', 'hem_mm')):
        pr = 'CUSTOM'
    q['preset'] = pr
    warn = []
    if changed:
        warn.append("Changed since Generate (%s): the export uses the values of the last Generate. Run Generate "
                    "again to use the new ones." % ", ".join(changed))
    gone, moved = [], []
    for name, key in res.get('mesh_keys', {}).items():
        ob = bpy.data.objects.get(name)
        if ob is None or ob.type != 'MESH':
            gone.append(name)
        elif mesh_key(context, ob, used.get('use_modifiers', True)) != key:
            moved.append(name)
    err = None
    if gone or moved:
        err = "The model changed since Generate pattern (%s): run Generate again." % ", ".join(gone + moved)
    return lite_gate(q), warn, err


def _wh(ex):
    x0, y0, x1, y1 = geom2d.bbox(ex['rings'][0]['pts'])
    if ex.get('up') is not None:
        a = math.pi / 2 - ex['up']
        pts = [(x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)) for x, y in ex['rings'][0]['pts']]
        x0, y0, x1, y1 = geom2d.bbox(pts)
    return x1 - x0, y1 - y0


def _jsonable(p):
    return {k: (sorted(v) if isinstance(v, set) else v) for k, v in p.items()}


def _key(context):
    return context.scene.name_full if hasattr(context.scene, 'name_full') else context.scene.name


def cached(context):
    """The result of the last Generate in this scene, or None when it was undone (scene token differs)."""
    res = _CACHE.get(_key(context))
    if res is None or context.scene.get(TOKEN) != res.get('token'):
        return None
    return res


def clear_cache(context):
    return _CACHE.pop(_key(context), None) is not None


# ---------------------------------------------------------------- layout and export

def info_lines(res, p):
    n = len(res['objects'])
    lines = ["Model: %s, %.0f mm along its longest side%s; 1 Blender unit = %g mm%s." % (
        ", ".join(res['objects']), res.get('longest_mm', max(i['longest_mm'] for i in res['info'])),
        " (all objects together)" if n > 1 else "", res['mm_per_unit'],
        " (Target size)" if p['use_target_size'] else "")]
    lines.append("Material: %s, thickness %g mm (%s), strain limit %g %%, seam allowance %g mm, hem %g mm." % (
        p['preset'].title(), p['thickness_mm'], p['surface_ref'], p['max_strain_pct'], p['allowance_mm'], p['hem_mm']))
    if p['thickness_mm'] > 0 and p['surface_ref'] != 'NONE':
        lines.append("The pattern is the middle of the material: %g mm %s the model surface." % (
            p['thickness_mm'] / 2, "inside" if p['surface_ref'] == 'OUTER' else "outside"))
    lines.append("Cut on the black line. Join the edges that meet on the model.")
    return lines


def layout(res, p):
    """Pages of the cached result with the current layout settings. -> (pages, warnings)."""
    lite_gate(p)          # PatternFlat Lite
    try:
        pages, warn = draw.pages(res['exports'], res['seams'], p, res['name'], info_lines(res, p),
                                 None, res['pairs'] if p['detect_pairs'] else None)
    except ValueError as ex:
        raise PFError(str(ex))
    # PatternFlat Lite: one page. Checked here, so Generate and Export both refuse (the page settings, the seam
    # allowance and the hem can be changed between Generate and Export)
    if len(pages) != 1 or pages[0]['kind'] != 'sheet':
        raise PFError("The pattern needs %d %s pages at real size with these settings. PatternFlat Lite prints one page: "
                      "make the model smaller (Model, Target size), reduce the margin, gap, seam allowance or hem, or "
                      "get the full version (multi-page tiling with an overview page)."
                      % (max(len(pages), 2), "Letter" if p['paper'] == 'LETTER' else "A4"))
    return pages, warn


def resolve_dir(path):
    """Absolute export folder, or None when the path is relative (//) and the .blend is not saved: Blender's
    temporary folder is deleted on quit, so the files would be lost (finding 2 of the 0.1.0 review)."""
    path = path or "//patternflat_lite/"
    if path.startswith("//") and not bpy.data.filepath:
        return None
    return os.path.normpath(os.path.abspath(bpy.path.abspath(path)))


UNSAVED = "Save the .blend file first, or set an absolute export folder (Export, Folder)."


def export(res, p, folder, name=None):
    """Write the PDF (spec 6.5; PatternFlat Lite: PDF only). -> (files, overwritten). Raises PFError."""
    lite_gate(p)          # PatternFlat Lite
    name = name or res['name']
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name) or "pattern"
    pages, warn = layout(res, p)
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as ex:
        raise PFError("Cannot write to %s: %s." % (folder, ex.strerror or ex))
    written, over = [], 0
    try:
        targets = []
        if p['export_pdf']:
            targets.append(os.path.join(folder, safe + "_pattern.pdf"))
            if os.path.exists(targets[-1]):
                over += 1
            pdfout.write(targets[-1], pages, title="%s pattern" % name, producer="PatternFlat Lite %s" % const.VERSION)
            written.append(targets[-1])
    except OSError as ex:
        for f in written:
            try:
                os.remove(f)
            except OSError:
                pass
        raise PFError("Cannot write to %s: %s." % (folder, ex.strerror or ex))
    return written, over, warn, pages


def calibration(p, folder):
    lite_gate(p)          # PatternFlat Lite
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "calibration_%s.pdf" % p['paper'].lower())
        pdfout.write(path, [draw.calibration_page(p)], title="PatternFlat Lite calibration page",
                     producer="PatternFlat Lite %s" % const.VERSION)
    except OSError as ex:
        raise PFError("Cannot write to %s: %s." % (folder, ex.strerror or ex))
    return path


# ---------------------------------------------------------------- check model, suggest seams

def check(context, ob, p):
    """Read-only facts about the model (spec 4.3 patternflat.check). -> (lines, warnings)."""
    import bmesh
    lines, warnings = [], []
    dg = context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg)) if p['use_modifiers'] else bpy.data.meshes.new_from_object(ob)
    try:
        me.transform(ob.matrix_world)
        co = np.empty(len(me.vertices) * 3)
        me.vertices.foreach_get('co', co)
        co = co.reshape(-1, 3)
        if not len(me.polygons):
            return ["%s: the model has no faces." % ob.name], ["The model has no faces."]
        ext = co.max(0) - co.min(0)
        k = p['target_mm'] / max(ext.max(), 1e-30) if p['use_target_size'] else context.scene.unit_settings.scale_length * 1000
        bm = bmesh.new()
        bm.from_mesh(me)
        ngons = sum(1 for f in bm.faces if len(f.verts) > 4)
        tris = sum(len(f.verts) - 2 for f in bm.faces)
        nm = sum(1 for e in bm.edges if len(e.link_faces) > 2)
        opn = sum(1 for e in bm.edges if len(e.link_faces) == 1)
        zero = sum(1 for f in bm.faces if f.calc_area() < 1e-12 / max(k * k, 1e-30) or f.calc_area() <= 0)
        incons = sum(1 for e in bm.edges if len(e.link_faces) == 2 and not e.is_contiguous)
        bm.free()
        seams = sum(1 for e in ob.data.edges if e.use_seam)
        lines.append("Size %.0f x %.0f x %.0f mm" % (ext[0] * k, ext[1] * k, ext[2] * k))
        lines.append("1 Blender unit = %g mm" % k)
        lines.append("%d faces, %d triangles" % (len(me.polygons), tris))
        lines.append("%d n-gons, %d seam edges" % (ngons, seams))
        lines.append("%d open edges, %d non-manifold" % (opn, nm))
        lines.append("%d zero-area faces" % zero)
        if incons:
            warnings.append("%d edges join faces with opposite normals (Mesh > Normals > Recalculate Outside)." % incons)
        longest = ext.max() * k
        if longest < 30 or longest > 3000:
            warnings.append("The model is %.0f mm along its longest side: wrong scale? Set Target size." % longest)
        s = ob.scale
        if max(abs(s[0] - 1), abs(s[1] - 1), abs(s[2] - 1)) > 1e-4:
            warnings.append("Object scale is not applied (%.3g, %.3g, %.3g)." % tuple(s))
        if ob.modifiers:
            lines.append("Modifiers: %s%s" % (", ".join(m.name for m in ob.modifiers),
                                              "" if p['use_modifiers'] else " (not used)"))
        if tris > p['max_faces']:
            warnings.append(PR.over_limit_text(tris, p['max_faces']))
        if not seams:
            lines.append("No seams: automatic seams on Generate" if p['auto_seams_if_none'] else
                         "No seams, automatic seams off: one piece")
    finally:
        bpy.data.meshes.remove(me)
    return lines, warnings


def suggest(context, ob, p):
    """Automatic seams written to the base mesh (spec 4.3 patternflat.suggest_seams): the same automatic seams
    and split rounds as Generate, computed on a triangulated copy of the base mesh, mapped back to the base
    faces by majority, and written as use_seam on the edges between different pieces. -> number of seam edges."""
    lite_gate(p)          # PatternFlat Lite
    me = ob.data
    if not len(me.polygons):
        raise PFError("The model has no faces.")
    if ob.modifiers and p['use_modifiers']:
        dg = context.evaluated_depsgraph_get()
        ev = ob.evaluated_get(dg)
        if len(ev.data.polygons) != len(me.polygons):
            raise PFError("Modifiers change the topology: suggest seams on the base mesh or apply them.")
    q = dict(p, use_modifiers=False, force_auto_seams=True, refine_mm=0.0)   # base edges: no refined mesh
    # user seams must not steer the clustering: work on a copy without them
    vl = context.view_layer
    sel0 = [o.name for o in context.selected_objects]
    act0 = vl.objects.active.name if vl.objects.active else None
    tmp_me = me.copy()
    tmp_me.edges.foreach_set('use_seam', np.zeros(len(tmp_me.edges), bool))
    tmp = bpy.data.objects.new(const.TMP_PREFIX + "_suggest", tmp_me)
    tmp.matrix_world = ob.matrix_world
    context.scene.collection.objects.link(tmp)
    try:
        S = _solve(context, tmp, q)
    finally:
        bpy.data.objects.remove(tmp)
        bpy.data.meshes.remove(tmp_me)
        for o in context.selected_objects:
            o.select_set(False)
        for nm in sel0:
            o = bpy.data.objects.get(nm)
            if o is not None:
                o.select_set(True)
        if act0:
            vl.objects.active = bpy.data.objects.get(act0)
    nf = len(me.polygons)
    lab = np.full(S['T'].nf, -1, np.int64)
    for k, d in enumerate(S['pieces']):
        lab[d['mask']] = k
    votes = {}
    for tf, sf in enumerate(S['src_face'].tolist()):
        votes.setdefault(sf, {})
        votes[sf][lab[tf]] = votes[sf].get(lab[tf], 0) + S['fa'][tf]
    face_lab = np.full(nf, -1, np.int64)
    for sf, v in votes.items():
        face_lab[sf] = max(v.items(), key=lambda kv: kv[1])[0]
    # base edges between faces of different pieces
    seam = np.zeros(len(me.edges), bool)
    ef = {}
    for f in me.polygons:
        for ek in f.edge_keys:
            ef.setdefault(ek, []).append(f.index)
    key_e = {e.key: e.index for e in me.edges}
    for ek, fs in ef.items():
        if len(fs) == 2 and face_lab[fs[0]] != face_lab[fs[1]]:
            seam[key_e[ek]] = True
    # cuts inside a piece (a cylinder cut open, hard-surface creases), not darts, mapped by source vertices
    T = S['T']
    sv = S['src_vert']
    inner = np.nonzero(S['cut'] & ~S['dart'] & (T.ecnt == 2))[0]
    for a, b in T.ev[inner].tolist():
        k = (min(sv[a], sv[b]), max(sv[a], sv[b]))
        if k in key_e:
            seam[key_e[k]] = True
    me.edges.foreach_set('use_seam', seam)
    me.update()
    return int(seam.sum()), len(set(face_lab.tolist()))


def result_json(res, extra=None):
    """JSON for Scene.patternflat_result (spec 4.3)."""
    out = dict(ok=res.get('ok', False), head=res.get('head', ''), messages=res.get('messages', []),
               warnings=res.get('warnings', []), pieces=res.get('pieces', []), sheets=res.get('sheets', 0),
               tiles=res.get('tiles', 0), worst_strain_pct=res.get('worst_strain_pct', 0.0),
               seconds=res.get('seconds', 0.0), files=res.get('files', []),
               limit=res.get('params_used', {}).get('max_strain_pct'))
    if extra:
        out.update(extra)
    return json.dumps(out, default=float)
