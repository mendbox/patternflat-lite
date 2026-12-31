# SPDX-License-Identifier: GPL-3.0-or-later
"""Export pieces: the flattened islands turned into plain-Python drawings (lists of points in mm), ready for
offset.py, layout.py and draw.py. numpy for the input arrays, no bpy.

Cut lines (README, deviation 5): user seams are drawn exactly as flattened. Automatic seam chains run
along mesh edges and are stair steps on coarse meshes; smooth_chains() smooths both sides of such a chain with the
same filter on the same 3D chain vertices and keeps the change only when the sides still match. The seam lengths of
the overview index and the seam side check are measured on the drawn lines (run_len).
"""
import math

import numpy as np

from . import geom2d


def up_angle(T, pos, faces, up=(0.0, 0.0, 1.0)):
    """Spec 5.10: direction of the world `up` axis on the pattern, radians, or None when it is undefined."""
    tl = T.ls[faces][:, None] + np.arange(3)
    P = T.co[T.lv[tl]]
    Q = pos[tl]
    e1, e2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    n = np.cross(e1, e2)
    area = np.linalg.norm(n, axis=1) / 2
    n = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    u = np.asarray(up, float)
    u3 = u[None, :] - (n @ u)[:, None] * n
    a11, a12, a22 = (e1 * e1).sum(1), (e1 * e2).sum(1), (e2 * e2).sum(1)
    b1, b2 = (u3 * e1).sum(1), (u3 * e2).sum(1)
    det = a11 * a22 - a12 * a12
    ok = det > 1e-12
    det = np.where(ok, det, 1)
    al = (b1 * a22 - b2 * a12) / det
    be = (a11 * b2 - a12 * b1) / det
    d1, d2 = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
    u2 = al[:, None] * d1 + be[:, None] * d2
    l3 = np.linalg.norm(u3, axis=1)
    l2 = np.maximum(np.linalg.norm(u2, axis=1), 1e-30)
    w = np.where(ok & (l3 >= 0.2), area * l3, 0)
    s = (w[:, None] * u2 / l2[:, None]).sum(0)
    if np.hypot(*s) < 1e-9 * max(float(area.sum()), 1e-30):
        return None
    return math.atan2(s[1], s[0])


def _taubin(P, closed, iters, cap_frac, lam=0.5, mu=-0.53):
    """Taubin (lambda | mu) smoothing of a polyline (numpy (n, 2)): stair steps (high frequencies) are removed,
    smooth curvature (low frequencies: a circle of 12 or more segments) is kept within 0.1 %, so a curved seam does
    not shrink. Open: the ends stay. Every point stays within cap_frac x its mean adjacent edge length."""
    n = len(P)
    if iters <= 0 or n < 3:
        return P.copy()
    if closed:
        el = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
        cap = cap_frac * 0.5 * (el + np.roll(el, 1))
    else:
        el = np.linalg.norm(P[1:] - P[:-1], axis=1)
        cap = np.zeros(n)
        cap[1:-1] = cap_frac * 0.5 * (el[:-1] + el[1:])
    Q = P.copy()
    for _ in range(iters):
        for f in (lam, mu):
            if closed:
                lap = 0.5 * (np.roll(Q, 1, 0) + np.roll(Q, -1, 0)) - Q
            else:
                lap = np.zeros_like(Q)
                lap[1:-1] = 0.5 * (Q[:-2] + Q[2:]) - Q[1:-1]
            Q = Q + f * lap
        d = Q - P
        dl = np.linalg.norm(d, axis=1)
        k = dl > np.maximum(cap, 1e-30)
        Q[k] = P[k] + d[k] * (cap[k] / dl[k])[:, None]
    return Q


def chain_side(T, nxt, pos, uvid, ch, side):
    """Points (m + 1, 2) of the chain's vertices on one side and the uv vertex id of each. (None, None) when an edge
    of the chain has no loop on this side (inconsistent normals)."""
    verts, edges = ch['verts'], ch['edges']
    byedge = {int(T.le[l]): l for l in ch['sides'][side]}
    pts = np.zeros((len(verts), 2))
    ids = np.zeros(len(verts), np.int64)
    for j, e in enumerate(edges):
        l = byedge.get(int(e))
        if l is None:
            return None, None
        a, b = (l, nxt[l]) if T.lv[l] == verts[j] else (nxt[l], l)
        pts[j], pts[j + 1] = pos[a], pos[b]
        ids[j], ids[j + 1] = uvid[a], uvid[b]
    return pts, ids


def _plen(Q, closed):
    R = np.vstack((Q, Q[:1])) if closed else Q
    return float(np.linalg.norm(np.diff(R, axis=0), axis=1).sum())


def smooth_chains(T, nxt, pos, uvid, chains, frozen, iters=6, cap=0.6):
    """Cut-line smoothing of AUTOMATIC seam chains (README, deviation 5). Both sides of a chain are
    smoothed by the same filter over the same chain vertices (a closed chain periodically, without a fixed point; an
    open chain with its two 3D end vertices fixed), so both sides stay images of the same 3D chain. A strength is used only when the two sides do not differ more than before (+0.05 mm or
    0.05 %): a seam along a crease (a cap on a band) is curved on one side and straight on the other, and is then
    left as it is. Chains with a user seam edge (frozen[ci]) are never changed.
    -> (cut positions per loop: a copy of pos with the smoothed boundary vertices, number of chains smoothed)."""
    cpos = pos.copy()
    new = {}
    done = 0
    for ci, ch in enumerate(chains):
        if frozen[ci] or len(ch['edges']) < 2:
            continue
        sides = [chain_side(T, nxt, pos, uvid, ch, s) for s in (0, 1)]
        if any(sd[0] is None for sd in sides):
            continue
        closed = bool(ch.get('closed')) and ch['verts'][0] == ch['verts'][-1]
        P0, P1 = sides[0][0], sides[1][0]
        if closed:
            P0, P1 = P0[:-1], P1[:-1]
        d0 = abs(_plen(P0, closed) - _plen(P1, closed))
        tol = max(0.05, 0.0005 * float(ch['L3']))
        for it in sorted({iters, iters // 2, 1}, reverse=True):
            if it <= 0:
                continue
            Q0, Q1 = _taubin(P0, closed, it, cap), _taubin(P1, closed, it, cap)
            if abs(_plen(Q0, closed) - _plen(Q1, closed)) <= d0 + tol:
                for Q, (_, ids) in ((Q0, sides[0]), (Q1, sides[1])):
                    for k in (range(len(Q)) if closed else range(1, len(Q) - 1)):
                        new[int(ids[k])] = Q[k]
                done += 1
                break
    if new:
        u = np.array(sorted(new), np.int64)
        table = np.full(int(uvid.max()) + 1, -1, np.int64)
        table[u] = np.arange(len(u))
        vals = np.array([new[int(x)] for x in u])
        hit = table[uvid]
        k = hit >= 0
        cpos[k] = vals[hit[k]]
    return cpos, done


def chain_lengths(T, nxt, pos, ch):
    """(LA, LB): lengths of the two sides of a chain on the pattern (positions per loop)."""
    return tuple(sum(float(np.hypot(*(pos[nxt[l]] - pos[l]))) for l in ch['sides'][s]) for s in (0, 1))


def build(T, nxt, pos, piece, rings, chains, p):
    """One export piece. piece: dict from core (id, status, ...). rings: outline.rings() on the final cut positions
    (smooth_chains). chains: outline.seam_chains() (all).
    The drawn rings are simplified per run (RDP with p['simplify_mm'], run ends kept, spec 5.7.4). Returns a dict of
    plain lists. 'run_len': drawn length by (chain, side)."""
    tol = p.get('simplify_mm', 0.05)
    loop_key = {}
    for ci, ch in enumerate(chains):
        for side, loops in enumerate(ch['sides']):
            for l in loops:
                loop_key[l] = (ci, side)
    out_rings, run_len = [], {}
    for ring in rings:
        loops = ring['loops']
        n = len(loops)
        keys = [loop_key.get(l, (None, None)) for l in loops]
        # start at a run boundary
        start = 0
        for i in range(n):
            if keys[i] != keys[i - 1]:
                start = i
                break
        loops = loops[start:] + loops[:start]
        keys = keys[start:] + keys[:start]
        kinds = ring['kinds'][start:] + ring['kinds'][:start]
        Q = [tuple(pos[l]) for l in loops]
        runs = []
        i = 0
        while i < n:
            j = i
            while j + 1 < n and keys[j + 1] == keys[i]:
                j += 1
            runs.append((i, j))
            i = j + 1
        # drawn ring: each run simplified on its own, its ends kept
        keep = []
        for a, b in runs:
            pts = [Q[k % n] for k in range(a, b + 2)]
            idx = geom2d.rdp(pts, tol) if tol > 0 else list(range(len(pts)))
            keep += [a + k for k in idx[:-1]]
        if len(keep) < 3:
            keep = list(range(n))
        newi = {old: k for k, old in enumerate(keep)}
        D = [Q[k] for k in keep]
        m = len(D)
        out_rings.append(dict(pts=D, kinds=[kinds[k] for k in keep], outer=ring['outer']))
        for a, b in runs:
            ci, side = keys[a]
            if ci is None or kinds[a] == 'OPEN':
                continue
            i0 = newi[a]
            cnt = (newi.get((b + 1) % n, 0) - i0) % m or m
            seg = [D[(i0 + k) % m] for k in range(cnt + 1)]
            run_len[(ci, side)] = run_len.get((ci, side), 0.0) + geom2d.ring_length(seg, closed=False)
    return dict(id=piece['id'], status=piece['status'], strain_p95=piece['strain_p95'], strain_max=piece['strain_max'],
                rings=out_rings, run_len=run_len)


def zigzag2d(rings):
    """Share of cut-line vertices (seam runs only) where the line turns by more than 35 degrees."""
    n = turns = 0
    for r in rings:
        pts, kinds = r['pts'], r['kinds']
        m = len(pts)
        for i in range(m):
            if kinds[i - 1] == 'OPEN' or kinds[i] == 'OPEN':
                continue
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % m]
            d1 = (b[0] - a[0], b[1] - a[1])
            d2 = (c[0] - b[0], c[1] - b[1])
            l = math.hypot(*d1) * math.hypot(*d2)
            if l <= 0:
                continue
            n += 1
            turns += (d1[0] * d2[0] + d1[1] * d2[1]) / l < math.cos(math.radians(35))
    return turns / max(n, 1)
