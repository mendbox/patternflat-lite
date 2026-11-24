# SPDX-License-Identifier: GPL-3.0-or-later
"""Outline rings of a piece (spec 5.7) and seams as pairs of edge runs (spec 5.8). numpy, no bpy.
T is a uvlab.Topo (only its arrays are used)."""
import math

import numpy as np

from . import geom2d

SEAM, DART, OPEN = 'SEAM', 'DART', 'OPEN'


def boundary_loops(T, mask, cut):
    loops = np.nonzero(mask[T.lp])[0]
    e = T.le[loops]
    return loops[cut[e] | (T.ecnt[e] != 2)]


def rings(T, nxt, mask, pos, uvid, cut, dart):
    """Closed rings of directed boundary half-edges (interior on the left: faces are counter-clockwise in the
    pattern). -> list of dict(loops, pts, kinds, edges, area, outer) with the outer ring first."""
    bl = boundary_loops(T, mask, cut).tolist()
    start = {}
    for l in bl:
        start.setdefault(int(uvid[l]), []).append(l)
    used = set()
    out = []
    for l0 in bl:
        if l0 in used:
            continue
        ring = []
        l = l0
        guard = 0
        while l not in used and guard <= len(bl):
            used.add(l)
            ring.append(l)
            nx = [m for m in start.get(int(uvid[nxt[l]]), ()) if m not in used]
            if not nx:
                break
            if len(nx) > 1:      # pinch vertex: take the sharpest left turn
                a, b = pos[l], pos[nxt[l]]
                din = math.atan2(b[1] - a[1], b[0] - a[0])

                def turn(m):
                    c = pos[nxt[m]]
                    d = math.atan2(c[1] - b[1], c[0] - b[0]) - din
                    return (d + math.pi) % (2 * math.pi)
                nx.sort(key=turn)
                l = nx[0]
            else:
                l = nx[0]
            guard += 1
        pts = [tuple(pos[x]) for x in ring]
        edges = [int(T.le[x]) for x in ring]
        kinds = [OPEN if T.ecnt[e] == 1 else (DART if dart[e] else SEAM) for e in edges]
        out.append(dict(loops=ring, pts=pts, edges=edges, kinds=kinds, area=geom2d.signed_area(pts)))
    out.sort(key=lambda r: -abs(r['area']))
    for i, r in enumerate(out):
        r['outer'] = i == 0
    return out


def seam_chains(T, nxt, isl, cut, dart, pos):
    """Seams (spec 5.8): maximal chains of cut manifold edges with a constant island pair, broken at vertices
    where the seam valence is not 2. -> list of dict(verts, edges, pieces=(a, b), dart, L3, sides=[fwd loops,
    bwd loops], LA, LB)."""
    pair_of = np.full(T.ne, -1, np.int64)
    pair_of[T.pe] = np.arange(len(T.pe))
    E = np.nonzero(cut & (T.ecnt == 2))[0]
    key = {}
    for e in E.tolist():
        k = pair_of[e]
        a, b = int(isl[T.pf0[k]]), int(isl[T.pf1[k]])
        key[e] = (min(a, b), max(a, b), bool(dart[e]))
    val = np.zeros(T.nv, np.int64)
    np.add.at(val, T.ev[E].ravel(), 1)
    at = {}
    for e in E.tolist():
        for v in T.ev[e].tolist():
            at.setdefault(v, []).append(e)
    seen = set()
    chains = []

    def walk(v, e):
        """From vertex v over edge e and on while the seam goes straight through valence-2 vertices with the
        same island pair. -> list of (edge, far vertex)."""
        out = []
        while True:
            a, b = T.ev[e].tolist()
            w = b if a == v else a
            out.append((e, w))
            if val[w] != 2:
                break
            others = [f for f in at[w] if f != e]
            if len(others) != 1:
                break
            f = others[0]
            if f in seen or key[f] != key[e]:
                break
            seen.add(f)
            e, v = f, w
        return out

    for e0 in E.tolist():
        if e0 in seen:
            continue
        seen.add(e0)
        a, b = T.ev[e0].tolist()
        fwd = walk(a, e0)
        verts = [a] + [w for _, w in fwd]
        edges = [e for e, _ in fwd]
        closed = verts[-1] == verts[0]
        if not closed:
            back = walk(b, e0)[1:]
            verts = [w for _, w in back][::-1] + verts
            edges = [e for e, _ in back][::-1] + edges
        if verts[-1] < verts[0]:
            verts, edges = verts[::-1], edges[::-1]
        chains.append(dict(verts=verts, edges=edges, key=key[e0], closed=closed))
    out = []
    for ch in chains:
        verts, edges = ch['verts'], ch['edges']
        sides = [[], []]
        for j, e in enumerate(edges):
            k = pair_of[e]
            for l in (int(T.pl0[k]), int(T.pl1[k])):
                sides[0 if T.lv[l] == verts[j] else 1].append(l)
        LA = sum(float(np.hypot(*(pos[nxt[l]] - pos[l]))) for l in sides[0])
        LB = sum(float(np.hypot(*(pos[nxt[l]] - pos[l]))) for l in sides[1])
        L3 = float(T.elen[edges].sum())
        out.append(dict(verts=verts, edges=edges, pieces=ch['key'][:2], dart=ch['key'][2], closed=ch['closed'],
                        sides=sides, LA=LA, LB=LB, L3=L3))
    return out


def notch_points(T, nxt, chain, pos, spacing=50.0):
    """Paired notches (spec 5.8): fractions of the 3D arc, placed on the same 3D edge and parameter on both
    sides. -> list per side of (point, inward unit normal), plus the fractions."""
    L = chain['L3']
    n = int(round(L / spacing))
    fr = [j / n for j in range(1, n)] if n >= 2 else []
    if not fr and L >= 30:
        fr = [0.5]
    edges, verts = chain['edges'], chain['verts']
    cum = np.concatenate(([0.0], np.cumsum(T.elen[edges])))
    out = [[], []]
    for f in fr:
        s = f * L
        j = int(min(np.searchsorted(cum, s, side='right') - 1, len(edges) - 1))
        t = (s - cum[j]) / max(T.elen[edges[j]], 1e-30)
        for side, loops in enumerate(chain['sides']):
            for l in loops:
                if T.le[l] != edges[j]:
                    continue
                a, b = pos[l], pos[nxt[l]]
                tt = t if T.lv[l] == verts[j] else 1 - t
                p = (a[0] + (b[0] - a[0]) * tt, a[1] + (b[1] - a[1]) * tt)
                out[side].append((p, geom2d.left_normal(tuple(a), tuple(b))))
    return out, fr
