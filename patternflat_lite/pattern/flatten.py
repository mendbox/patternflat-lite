# SPDX-License-Identifier: GPL-3.0-or-later
"""Flattening of the islands (spec 5.4), real-size scale, strain metric (5.5, 5.6) and the dart loop (5.5).

Thin wrapper around the shared UVReady code instead of autouv.unwrap_best (spec 13.1): unwrap_best works on the
whole mesh with UVReady's `state`/`p` dicts and judges islands by UVReady's area+angle measure. Here an island is
unwrapped alone (its faces selected) with each solver (autouv._unwrap), the exact rigid unfolding (uvlab.unfold)
and the mean-plane projection (uvlab.project) are added as candidates, and the pattern cost of spec 5.6 picks the
winner. UV vertex identity is topological (loops of one vertex joined through non-cut edges), not positional as
in uvlab.uv_cut: the two sides of a dart that did not open would otherwise merge.
"""
import hashlib
import math

import bpy
import numpy as np

from ..pipeline import autouv as A
from ..pipeline import uvlab as L
from . import geom2d, seams as S


def components(n, a, b):
    """Connected components of n nodes joined by the pairs (a, b): a label per node, 0 .. count - 1, numbered by
    their smallest node. numpy hooking and pointer jumping (a few passes); the shared uvlab version is a Python
    union-find that took 10 of 45 s at 24k faces."""
    lab = np.arange(n, dtype=np.int64)
    a = np.asarray(a, np.int64)
    b = np.asarray(b, np.int64)
    if n and len(a):
        while True:
            la, lb = lab[a], lab[b]
            diff = la != lb
            if not diff.any():
                break
            la, lb = la[diff], lb[diff]
            m = np.minimum(la, lb)
            np.minimum.at(lab, la, m)          # hook both roots onto the smaller label
            np.minimum.at(lab, lb, m)
            while True:
                nx = lab[lab]
                if (nx == lab).all():
                    break
                lab = nx
    _, inv = np.unique(lab, return_inverse=True)
    return inv.reshape(-1)


def solvers():
    return ['ANGLE_BASED'] + (['MINIMUM_STRETCH'] if A.unwrap_method() == 'MINIMUM_STRETCH' else [])


class Flat:
    def __init__(self, ob, cut, max_strain_pct=3.0, max_darts=6, auto_darts=True, log=None, search=1, cache=None):
        self.ob, self.me = ob, ob.data
        # island results by (faces, cuts on its edges): the split rounds flatten again only the islands that
        # changed (finding 9 of the 0.1.0 review); the result of an island depends on nothing else
        # Only the islands of the last run and the merge tries that were kept stay in it (run_iter, trial).
        self.cache = cache if cache is not None else {}
        self.T = T = L.Topo(self.me)
        nxt = np.arange(T.nl) + 1
        nxt[T.ls + T.lt - 1] = T.ls
        self.nxt = nxt
        self.cut = cut.copy()
        self.dart = np.zeros(T.ne, bool)
        self.lim = max_strain_pct
        self.max_darts = max_darts
        self.auto_darts = auto_darts
        self.search = search
        self.methods = solvers()
        self.log = log if log is not None else []
        self.K = L.angle_defect(T)[0]
        self.pos = np.zeros((T.nl, 2))          # final mm position per loop
        # faces of crumbs that a larger piece took in (merge rounds, README deviation 20): flattened with their
        # piece but left out of its strain judgment
        self.detail = np.zeros(T.nf, bool)
        self.topology()

    # ---------------------------------------------------------------- topology
    def topology(self, cut=None):
        T, nxt = self.T, self.nxt
        cut = self.cut if cut is None else cut
        joined = ~cut[T.pe]
        a0, b0 = T.pl0[joined], T.pl1[joined]
        a1, b1 = nxt[a0], nxt[b0]
        same = T.lv[a0] == T.lv[b0]
        x = np.concatenate((np.where(same, a0, a0), np.where(same, a1, a1)))
        y = np.concatenate((np.where(same, b0, b1), np.where(same, b1, b0)))
        uvid = components(T.nl, x, y)
        isl = components(T.nf, T.pf0[joined], T.pf1[joined])
        if cut is self.cut:
            self.uvid, self.isl = uvid, isl
        return uvid, isl

    # ---------------------------------------------------------------- unwrap
    def unwrap(self, mask, method, cut):
        """UV per loop (any scale) of the faces in mask, unwrapped with `method` along `cut`. One island (a dart
        try) is unwrapped on a small mesh of its own faces: Edit Mode on the whole temp mesh for every try cost
        about 0.1 s per try at 24k faces (finding 9 of the 0.1.0 review)."""
        if not mask.all() and int(mask.sum()) * 2 < len(mask):
            return self._unwrap_part(mask, method, cut)
        return self._unwrap_whole(mask, method, cut)

    def _edit_unwrap(self, ob, method):
        vl = bpy.context.view_layer
        for o in bpy.context.selected_objects:
            o.select_set(False)
        vl.objects.active = ob
        ob.select_set(True)
        ts = bpy.context.tool_settings
        mode0 = tuple(ts.mesh_select_mode)
        ts.mesh_select_mode = (False, False, True)
        try:
            bpy.ops.object.mode_set(mode='EDIT')
            try:
                A._unwrap(method)
            finally:
                bpy.ops.object.mode_set(mode='OBJECT')
        finally:
            ts.mesh_select_mode = mode0          # the user's select mode (finding 11 of the 0.1.0 review)

    def _unwrap_part(self, mask, method, cut):
        from . import prep
        T = self.T
        faces = np.nonzero(mask)[0]
        tl = (T.ls[faces][:, None] + np.arange(3)).ravel()
        vids = T.lv[tl]
        used, inv = np.unique(vids, return_inverse=True)
        me = bpy.data.meshes.new(prep.const.TMP_PREFIX + "_part")
        ob = None
        try:
            me.from_pydata(T.co[used].tolist(), [], inv.reshape(-1, 3).tolist())
            me.update()
            ne = len(me.edges)
            ev = np.empty(ne * 2, np.int64)
            me.edges.foreach_get('vertices', ev)
            ev = used[ev.reshape(-1, 2)]
            nv = T.nv
            key = np.minimum(ev[:, 0], ev[:, 1]) * nv + np.maximum(ev[:, 0], ev[:, 1])
            if not hasattr(self, '_ekey'):
                tk = np.minimum(T.ev[:, 0], T.ev[:, 1]).astype(np.int64) * nv + np.maximum(T.ev[:, 0], T.ev[:, 1])
                order = np.argsort(tk)
                self._ekey = (tk[order], order)
            sk, order = self._ekey
            orig = order[np.clip(np.searchsorted(sk, key), 0, len(sk) - 1)]
            me.edges.foreach_set('use_seam', cut[orig])
            me.vertices.foreach_set('select', np.ones(len(me.vertices), bool))
            me.edges.foreach_set('select', np.ones(ne, bool))
            me.polygons.foreach_set('select', np.ones(len(me.polygons), bool))
            me.uv_layers.new(name="PatternFlat")
            me.update()
            ob = bpy.data.objects.new(prep.const.TMP_PREFIX + "_part", me)
            prep.link_temp(ob)
            self._edit_unwrap(ob, method)
            uv = L._uv_array(me)
        finally:
            if ob is not None:
                bpy.data.objects.remove(ob)
            bpy.data.meshes.remove(me)
        out = np.zeros((T.nl, 2))
        out[tl] = uv
        return out

    def _unwrap_whole(self, mask, method, cut):
        T, me, ob = self.T, self.me, self.ob
        me.edges.foreach_set('use_seam', cut)
        me.polygons.foreach_set('select', mask)
        vsel = np.zeros(T.nv, bool)
        vsel[T.lv[mask[T.lp]]] = True
        me.vertices.foreach_set('select', vsel)
        esel = np.zeros(T.ne, bool)
        esel[T.le[mask[T.lp]]] = True
        me.edges.foreach_set('select', esel)
        me.update()
        self._edit_unwrap(ob, method)
        return L._uv_array(me).copy()

    # ---------------------------------------------------------------- evaluation
    def evaluate(self, mask, uv, uvid, cut):
        """Real-size scale (boundary half-edges), mirror fix, strain metric. uv: per loop (any scale).
        Returns dict or None when the island collapsed."""
        T, nxt = self.T, self.nxt
        loops = np.nonzero(mask[T.lp])[0]
        ids = uvid[loops]
        nid = int(uvid.max()) + 1
        cnt = np.maximum(np.bincount(ids, minlength=nid), 1)
        px = np.bincount(ids, weights=uv[loops, 0], minlength=nid) / cnt
        py = np.bincount(ids, weights=uv[loops, 1], minlength=nid) / cnt
        p = np.zeros((T.nl, 2))
        p[loops, 0] = px[ids]
        p[loops, 1] = py[ids]
        bl = loops[cut[T.le[loops]] | (T.ecnt[T.le[loops]] != 2)]
        L3 = float(T.elen[T.le[bl]].sum())
        L2 = float(np.linalg.norm(p[nxt[bl]] - p[bl], axis=1).sum())
        if L2 <= 1e-12 or L3 <= 0:
            return None
        s = L3 / L2
        c = p[loops].mean(0)
        p[loops] = (p[loops] - c) * s
        faces = np.nonzero(mask)[0]
        tri = p[T.ls[faces][:, None] + np.arange(3)]
        d1, d2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        if float((d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()) < 0:
            p[loops, 0] *= -1                         # whole island mirrored: flip before anything else
        td = L.tri_data(T, p)
        sel = mask[td['tp']]
        s1, s2, det, a3, uva = (td['s1'][sel], td['s2'][sel], td['det'][sel], td['area3'][sel], td['uva'][sel])
        tp = td['tp'][sel]
        e = np.maximum(np.abs(s1 - 1), np.abs(s2 - 1))
        sgn = np.where(uva > a3, 1, -1)
        if a3.sum() <= 0 or uva.sum() <= 1e-9 * a3.sum():
            return None
        w = np.where(self.detail[tp], 0.0, a3)
        if w.sum() <= 0:
            w = a3
        p95 = 100 * L.wpercentile(e, w, 95)
        pmax = 100 * L.wpercentile(e, w, 99.5)
        flip = float(w[det < 0].sum() / w.sum())
        s_area = math.sqrt(float(a3.sum() / uva.sum()))
        return dict(pos=p, loops=loops, p95=p95, pmax=pmax, flip=flip, e=e, sgn=sgn, tp=tp, a3=a3,
                    cost=p95 + 0.25 * pmax + 1000 * flip, scale_gap=abs(s_area - 1) * 100, L3=L3)

    def ok(self, ev):
        return ev is not None and ev['p95'] <= self.lim and ev['pmax'] <= 2.5 * self.lim and ev['flip'] == 0

    def best(self, mask, cut, raw=None, methods=None):
        """Best candidate for one island under `cut`: each solver (or only `methods`), unfold, projection."""
        uvid, isl = self.topology(cut)
        cands = []
        ms = methods or self.methods
        raws = raw or {m: self.unwrap(mask, m, cut) for m in ms}
        for m, uv in raws.items():
            cands.append((m, self.evaluate(mask, uv, uvid, cut)))
        base = raws[self.methods[0]] if self.methods[0] in raws else raws[ms[0]]
        islands = (isl, cut[self.T.pe], uvid)
        try:
            new, exact, cand = L.unfold(self.T, base, islands, mask)
            i = int(isl[np.nonzero(mask)[0][0]])
            if exact[i] or cand[i]:
                cands.append(('UNFOLD' if exact[i] else 'UNFOLD~', self.evaluate(mask, new, uvid, cut)))
        except Exception as ex:      # prototype: never let a candidate kill the run
            self.log.append("unfold failed: %r" % ex)
        try:
            new = L.project(self.T, base, islands)
            cands.append(('PROJECT', self.evaluate(mask, new, uvid, cut)))
        except Exception as ex:
            self.log.append("project failed: %r" % ex)
        cands = [(m, ev) for m, ev in cands if ev is not None]
        if not cands:
            return None
        m, ev = min(cands, key=lambda c: c[1]['cost'])
        ev['method'] = m
        ev['uvid'] = uvid
        ev['cands'] = {k: round(v['p95'], 3) for k, v in cands}
        return ev

    # ---------------------------------------------------------------- darts
    def pick_vertices(self, mask, ev, cut, k=1):
        """Dart tips (spec 5.5 step 2): interior vertices at least 2 edges from the border (else any interior
        vertex) with the largest area-weighted mean strain; ties by |angle defect|. k > 1 (prototype option
        `dart_search`, NOT in the spec): the k best that lie at least 1/6 of the island size apart."""
        T = self.T
        hops = S.edge_hops_from_border(T, mask, cut)
        if not hops:
            return []
        far = [v for v, h in hops.items() if h >= 2] or [v for v, h in hops.items() if h >= 1]
        if not far:
            return []
        acc = np.zeros(T.nv)
        wsum = np.zeros(T.nv)
        fv = T.lv[T.ls[ev['tp']][:, None] + np.arange(3)]
        for c in range(3):
            np.add.at(acc, fv[:, c], ev['e'] * ev['a3'])
            np.add.at(wsum, fv[:, c], ev['a3'])
        mean = acc / np.maximum(wsum, 1e-30)
        far = np.array(far)
        key = mean[far] + 1e-9 * np.abs(self.K[far])
        order = far[np.argsort(-key, kind='stable')]
        if k <= 1:
            return [int(order[0])]
        co = T.co
        size = float(np.linalg.norm(co[far].max(0) - co[far].min(0)))
        out = []
        for v in order.tolist():
            if all(np.linalg.norm(co[v] - co[u]) > size / 6 for u in out):
                out.append(v)
                if len(out) >= k:
                    break
        return out

    def rings_of(self, mask, ev, cut):
        from . import outline
        return outline.rings(self.T, self.nxt, mask, ev['pos'], ev['uvid'], cut, self.dart)

    def overlaps(self, mask, ev, cut):
        rings = self.rings_of(mask, ev, cut)
        return geom2d.self_intersections([r['pts'] for r in rings])

    def dart_loop(self, mask, ev):
        """spec 5.5. Returns (ev, darts, note). With self.search > 1 several dart tips are tried per step and the
        best acceptable one is kept (prototype option, see pick_vertices)."""
        from . import outline
        darts = 0
        note = ''
        while not self.ok(ev) and self.auto_darts and darts < self.max_darts:
            tips = self.pick_vertices(mask, ev, self.cut, self.search)
            if not tips:
                note = 'no interior vertex for a dart'
                break
            best = None
            why = 'no dart path'
            for v in tips:
                path = S.dart_path(self.T, mask, self.cut, v)
                if not path:
                    continue
                cut2 = self.cut.copy()
                cut2[path] = True
                # dart tries run only the solver that won for this island (half the unwraps: finding 9)
                solver = ev['method'] if ev.get('method') in self.methods else self.methods[0]
                new = self.best(mask, cut2, methods=[solver])
                if new is None:
                    why = 'island collapsed'
                    continue
                dart2 = self.dart.copy()
                dart2[path] = True
                rings = outline.rings(self.T, self.nxt, mask, new['pos'], new['uvid'], cut2, dart2)
                cross = geom2d.self_intersections([r['pts'] for r in rings])
                better = self.ok(new) or new['p95'] <= 0.95 * ev['p95']
                if cross:
                    why = 'outline crosses itself'
                elif not better:
                    why = 'p95 %.2f -> %.2f, gain < 5 %%' % (ev['p95'], new['p95'])
                elif best is None or new['cost'] < best[0]['cost']:
                    best = (new, cut2, dart2)
            if best is None:
                note = 'dart %d rolled back (%s)' % (darts + 1, why)
                break
            ev, self.cut, self.dart = best
            darts += 1
        self.topology()
        return ev, darts, note

    # ---------------------------------------------------------------- all islands
    def _key(self, mask):
        T = self.T
        faces = np.nonzero(mask)[0]
        loops = (T.ls[faces][:, None] + np.arange(3)).ravel()
        e = np.unique(T.le[loops])
        h = hashlib.sha1(faces.astype(np.int64).tobytes())
        h.update(np.packbits(self.cut[e]).tobytes())
        if self.detail[faces].any():
            h.update(np.packbits(self.detail[faces]).tobytes())
        return h.hexdigest(), loops

    def run(self):
        it = self.run_iter()
        while True:
            try:
                next(it)
            except StopIteration as st:
                return st.value

    def run_iter(self):
        """run() as a step generator: yields (None, stage) after every island (Generate can be cancelled there)."""
        self.topology()
        T = self.T
        ni = int(self.isl.max()) + 1
        pieces = []
        masks = [self.isl == i for i in range(ni)]    # darts renumber the islands: fix the face sets first
        keys = [self._key(m) for m in masks]
        todo = sum(1 for k, _ in keys if k not in self.cache)
        raws = None
        if todo > 4:          # many new islands: one unwrap of the whole mesh is cheaper than one per island
            allmask = np.ones(T.nf, bool)
            raws = {m: self.unwrap(allmask, m, self.cut) for m in self.methods}
        for i, mask in enumerate(masks):
            k, loops = keys[i]
            if k in self.cache:
                hit = self.cache[k]
                if hit is None:
                    pieces.append(dict(island=i, mask=mask, ev=None, status='FAILED', darts=0, cross=False,
                                       note='could not be flattened'))
                    continue
                ev, darts, note, dedges, pos, cross = hit
                self.cut[dedges] = True
                self.dart[dedges] = True
                self.pos[loops] = pos
                pieces.append(dict(island=i, mask=mask, ev=dict(ev), darts=darts, note=note, cross=cross, key=k))
                yield None, "flattening"
                continue
            hit = self._island(mask, k, loops, raws)
            if hit is None:
                pieces.append(dict(island=i, mask=mask, ev=None, status='FAILED', darts=0, cross=False,
                                   note='could not be flattened'))
                self.log.append("piece %d could not be flattened" % (i + 1))
                continue
            ev, darts, note, dedges, pos, cross = hit
            pieces.append(dict(island=i, mask=mask, ev=dict(ev), darts=darts, note=note, cross=cross, key=k))
            yield None, "flattening"
        # islands of earlier rounds that are gone (split or merged) never come back: their results are dropped
        live = {k for k, _ in keys}
        for k in [k for k in self.cache if k not in live]:
            del self.cache[k]
        self.topology()
        for pc in pieces:
            pc['island'] = int(self.isl[np.nonzero(pc['mask'])[0][0]])
            if pc['ev'] is not None:
                pc['ev']['uvid'] = self.uvid
        return pieces

    def _island(self, mask, k, loops, raws=None, pre=None):
        """One island under self.cut: best candidate, darts, outline check; the darts and positions are written to
        the state and the result to the cache. -> cache entry (ev, darts, note, dart edges, positions, outline
        crosses itself), or None when it could not be flattened. With `pre` (a merge try, core._merge_pieces) an
        island whose strain without darts is over pre x the limit is given up at once: -> False, nothing cached."""
        ev = self.best(mask, self.cut, raw=raws)
        if ev is None:
            self.cache[k] = None
            return None
        if pre is not None and not self.ok(ev) and (not self.auto_darts or ev['p95'] > pre * self.lim
                                                     or ev['flip'] > 0.02):
            return False
        dart0 = self.dart.copy()
        ev, darts, note = self.dart_loop(mask, ev)
        cross = bool(self.overlaps(mask, ev, self.cut))
        # keep only this island's positions: a full (loops, 2) array per piece costs about 5 MB at 100k faces
        # the UV vertex ids (int64 per loop of the whole mesh, 1.8 MB at 75k faces) are not kept either: a cached
        # entry is read for its strain and positions only, run_iter sets the ids of the final state
        self.pos[ev['loops']] = ev['pos'][ev['loops']]
        ev['pos'] = ev['uvid'] = None
        self.cache[k] = (dict(ev), darts, note, np.nonzero(self.dart & ~dart0)[0], self.pos[loops].copy(), cross)
        return self.cache[k]

    def trial(self, mask, cut, pre=2.0):
        """The faces `mask` as one island under `cut` (no darts in it), flattened as run_iter does it. The result
        goes to the cache, so a later run with the same island does not flatten it again; cuts, darts and islands
        of the state stay as they were, the positions of these faces are the new ones until undo() is called.
        undo() also drops the cache entry this try made: a rejected union is not asked for again, and thousands of
        tries on a large mesh would otherwise keep every one of them (memory).
        -> (True when the island is within the limit and its outline does not cross itself, undo, cache key)."""
        keep = (self.cut, self.dart, self.uvid, self.isl)
        self.cut, self.dart = cut.copy(), np.zeros(self.T.ne, bool)
        try:
            k, loops = self._key(mask)
            fresh = k not in self.cache
            old = self.pos[loops].copy()
            hit = self.cache[k] if k in self.cache else self._island(mask, k, loops, pre=pre)
        finally:
            self.cut, self.dart, self.uvid, self.isl = keep

        def undo():
            self.pos[loops] = old
            if fresh:
                self.cache.pop(k, None)
        if not hit:
            return False, undo, k
        self.pos[loops] = hit[4]
        return self.ok(hit[0]) and not hit[5], undo, k
