# SPDX-License-Identifier: GPL-3.0-or-later
"""Seam sources (spec 5.3): user seams, automatic seams through the shared UVReady segmentation (uvlab), and
the dart path search (spec 5.5 step 3, Dijkstra with heapq)."""
import heapq

import numpy as np

from ..pipeline import autouv as A
from ..pipeline import uvlab as L


def auto_seams(T, target_pieces=0, **over):
    """Charts of the UVReady segmentation (same steps as autouv.auto_uv up to the seams, without its split
    rounds). Returns (label per face, extra cut edges inside charts from uvlab.Hard). Does not write the mesh."""
    p = dict(A.DEFAULTS)
    p.update(over)
    sn = T.smoothed_normals(p['smooth_iters'], p['smooth_sigma'])
    hard = L.Hard(T, p['flat_tol'], p['flat_share'], p['flat_shell_share'], p['sharp'], p['cone_k'], p['region_k'],
                  p['disk_sum'], p['tube_sum'], p['shell_share']) if p['hard'] else None
    if hard is not None and not hard.any:
        hard = None
    start = hard.start_labels() if hard else None
    if target_pieces > 0:
        labels = L.cluster_hier(T, sn, rmin=p['rmin'], w_shape=p['w_shape'], cone=p['cone'], labels=start,
                                target=target_pieces)
    else:
        labels = L.cluster_hier(T, sn, rmin=p['rmin'], w_shape=p['w_shape'], cone=p['cone'], labels=start, hard=hard)
    labels, _ = L.smooth_boundaries(T, labels, p['border_passes'], hard=hard)
    labels = L.merge_small(T, sn, labels, min_share=p['min_share'], hard=hard, k_merge=p['k_merge'],
                           speck_share=p['speck_share'], speck_faces=p['speck_faces'])
    labels = L.relabel(labels)
    extra = np.zeros(T.ne, bool) if hard is None else hard.seams.copy()
    return labels, extra


def bisect(T, sn, mask, rounds=3, min_share=0.08, cut=None):
    """Cut the faces `mask` in two CONNECTED parts for a split round. Two proxies (variational shape approximation
    with two regions): the faces are split by the direction in which their smoothed normals `sn` vary most, then
    each part is grown again from its best-fitting face over neighbouring faces, nearest proxy normal first, and
    the proxies are set to the mean normals of the parts (`rounds` times). A dome falls into two halves, a cone
    into two gores, a bump leaves its surroundings. When the normals hardly vary or one part is under min_share of
    the area, the same is done with the face centres (two compact halves along the longest axis).
    `cut`: bool per edge, cuts inside the faces (hard-surface cuts, user seams): two faces are neighbours only
    over an edge that is not cut, so a part is never held together across a cut alone.
    -> bool per face (True = second part, False for the faces outside), or None when there are no two parts."""
    faces = np.nonzero(mask)[0]
    m = len(faces)
    if m < 2:
        return None
    w = T.fa[faces] + 1e-30
    local = np.full(T.nf, -1, np.int64)
    local[faces] = np.arange(m)
    k = mask[T.pf0] & mask[T.pf1]
    if cut is not None:
        k &= ~cut[T.pe]
    g0, g1 = local[T.pf0[k]], local[T.pf1[k]]
    nb = [[] for _ in range(m)]
    for x, y in zip(g0.tolist(), g1.tolist()):
        nb[x].append(y)
        nb[y].append(x)
    size = float(np.linalg.norm(T.fc[faces].max(0) - T.fc[faces].min(0))) or 1.0
    for X in (sn[faces], T.fc[faces] / size):
        mean = (X * w[:, None]).sum(0) / w.sum()
        d = X - mean
        val, vec = np.linalg.eigh((d * w[:, None]).T @ d)
        if val[-1] <= 1e-10 * w.sum():
            continue
        side = (d @ vec[:, -1]) > 0
        if side.all() or not side.any():
            continue
        for _ in range(rounds):
            prox = [(X[side == c] * w[side == c, None]).sum(0) / w[side == c].sum() for c in (False, True)]
            cost = np.stack([((X - q) ** 2).sum(1) for q in prox], 1)
            seeds = [int(np.where(side == c, cost[:, int(c)], np.inf).argmin()) for c in (False, True)]
            cl = cost.tolist()
            reg = [-1] * m
            heap = [(0.0, seeds[0], 0), (0.0, seeds[1], 1)]
            while heap:
                _, f, c = heapq.heappop(heap)
                if reg[f] >= 0:
                    continue
                reg[f] = c
                for g in nb[f]:
                    if reg[g] < 0:
                        heapq.heappush(heap, (cl[g][c], g, c))
            new = np.array(reg) == 1                 # faces not reached (another shell) stay in the first part
            if (new == side).all() or new.all() or not new.any():
                break
            side = new
        if side.all() or not side.any():
            continue
        # shorter border: a face mostly surrounded by the other part changes sides
        for _ in range(2):
            sg = np.where(side, 1.0, -1.0)
            acc = np.zeros(m)
            np.add.at(acc, g0, T.plen[k] * sg[g1])
            np.add.at(acc, g1, T.plen[k] * sg[g0])
            own = np.zeros(m)
            np.add.at(own, g0, T.plen[k])
            np.add.at(own, g1, T.plen[k])
            new = np.where(np.abs(acc) > 0.34 * own, acc > 0, side)
            if (new == side).all() or new.all() or not new.any():
                break
            side = new
        if min(w[side].sum(), w[~side].sum()) >= min_share * w.sum() or m <= 12:
            out = np.zeros(T.nf, bool)
            out[faces[side]] = True
            return out
    return None


def dart_path(T, face_mask, cut, start_v):
    """Shortest 3D path over the edges of the faces in `face_mask` from vertex `start_v` to the nearest vertex
    on the island border. `cut`: bool per edge (seams, darts, open edges) that the path may not run along and
    that defines the border. Returns a list of edge indices, or None."""
    loops = np.nonzero(face_mask[T.lp])[0]
    edges = np.unique(T.le[loops])
    border_e = edges[cut[edges] | (T.ecnt[edges] != 2)]
    border_v = set(T.ev[border_e].ravel().tolist())
    if not border_v or start_v in border_v:
        return None
    adj = {}
    for e in edges[~(cut[edges] | (T.ecnt[edges] != 2))].tolist():
        a, b = T.ev[e]
        a, b = int(a), int(b)
        w = float(T.elen[e])
        adj.setdefault(a, []).append((b, w, e))
        adj.setdefault(b, []).append((a, w, e))
    dist = {start_v: 0.0}
    prev = {}
    pq = [(0.0, start_v)]
    while pq:
        d, v = heapq.heappop(pq)
        if d > dist.get(v, 1e300):
            continue
        if v in border_v:
            path = []
            while v != start_v:
                u, e = prev[v]
                path.append(e)
                v = u
            return path[::-1]
        for u, w, e in adj.get(v, ()):
            nd = d + w
            if nd < dist.get(u, 1e300):
                dist[u] = nd
                prev[u] = (v, e)
                heapq.heappush(pq, (nd, u))
    return None


def edge_hops_from_border(T, face_mask, cut):
    """Edge-hop distance of every vertex of the island from its border (BFS). dict vertex -> hops."""
    loops = np.nonzero(face_mask[T.lp])[0]
    edges = np.unique(T.le[loops])
    border_e = edges[cut[edges] | (T.ecnt[edges] != 2)]
    hops = {int(v): 0 for v in T.ev[border_e].ravel().tolist()}
    adj = {}
    for e in edges.tolist():
        a, b = int(T.ev[e][0]), int(T.ev[e][1])
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    front = list(hops)
    while front:
        nxt = []
        for v in front:
            for u in adj.get(v, ()):
                if u not in hops:
                    hops[u] = hops[v] + 1
                    nxt.append(u)
        front = nxt
    return hops


# ---------------------------------------------------------------- clean borders for automatic seams

def labels_cut(T, labels):
    """bool per edge: chart borders."""
    cut = np.zeros(T.ne, bool)
    cut[T.pe[labels[T.pf0] != labels[T.pf1]]] = True
    return cut


def _border_chains(T, labels):
    """Chart borders as chains of edges between junction vertices (a vertex touching 3+ charts or an open /
    non-manifold edge). -> list of (vertex list, edge list, (a, b)); closed loops are left out."""
    k = labels[T.pf0] != labels[T.pf1]
    E = T.pe[k].tolist()
    key = {e: (int(min(a, b)), int(max(a, b))) for e, a, b in zip(E, labels[T.pf0[k]].tolist(), labels[T.pf1[k]].tolist())}
    vl = {}
    for f, v in zip(T.lp.tolist(), T.lv.tolist()):
        vl.setdefault(v, set()).add(int(labels[f]))
    junction = {v for v, s in vl.items() if len(s) > 2}
    junction |= set(T.ev[T.ecnt != 2].ravel().tolist())
    at = {}
    for e in E:
        for v in T.ev[e].tolist():
            at.setdefault(v, []).append(e)
    seen = set()
    out = []
    for e0 in E:
        if e0 in seen:
            continue
        seen.add(e0)
        a, b = T.ev[e0].tolist()
        def walk(v, e):
            verts, edges = [], []
            while True:
                x, y = T.ev[e].tolist()
                w = y if x == v else x
                verts.append(w)
                edges.append(e)
                if w in junction:
                    return verts, edges, True
                nx = [f for f in at.get(w, ()) if f != e and key[f] == key[e0]]
                if len(nx) != 1 or nx[0] in seen:
                    return verts, edges, nx and nx[0] == e0
                seen.add(nx[0])
                e, v = nx[0], w
        fv, fe, fend = walk(a, e0)
        if not fend or fv[-1] == a:
            continue                      # closed loop or broken: leave it
        bv, be, bend = walk(b, e0)
        if not bend:
            continue
        # bv starts with a (over e0 again): drop it
        verts = list(reversed(bv[1:])) + [a] + fv
        edges = list(reversed(be[1:])) + fe
        out.append((verts, edges, key[e0]))
    return out


def reroute(T, labels, chain):
    """One chart border between two junctions re-routed along the shortest 3D edge path inside its two charts;
    faces given back to the two charts. -> new labels, or None when the path is not shorter or does not split
    the two charts into exactly two parts."""
    verts, edges, (a, b) = chain
    u, v = verts[0], verts[-1]
    if u == v or len(edges) < 3:
        return None
    F = (labels == a) | (labels == b)
    loops = np.nonzero(F[T.lp])[0]
    region_e = np.unique(T.le[loops])
    inside = np.zeros(T.ne, bool)
    pin = F[T.pf0] & F[T.pf1]
    inside[T.pe[pin]] = True
    outer_v = set(T.ev[region_e[~inside[region_e]]].ravel().tolist()) - {u, v}
    adj = {}
    for e in region_e[inside[region_e]].tolist():
        x, y = int(T.ev[e][0]), int(T.ev[e][1])
        if x in outer_v or y in outer_v:
            continue
        w = float(T.elen[e])
        adj.setdefault(x, []).append((y, w, e))
        adj.setdefault(y, []).append((x, w, e))
    dist = {u: 0.0}
    prev = {}
    pq = [(0.0, u)]
    while pq:
        d, x = heapq.heappop(pq)
        if x == v:
            break
        if d > dist.get(x, 1e300):
            continue
        for y, w, e in adj.get(x, ()):
            nd = d + w
            if nd < dist.get(y, 1e300) - 1e-12:
                dist[y] = nd
                prev[y] = (x, e)
                heapq.heappush(pq, (nd, y))
    if v not in prev:
        return None
    path = []
    x = v
    while x != u:
        x, e = prev[x]
        path.append(e)
    old_len = float(T.elen[edges].sum())
    if set(path) == set(edges) or dist[v] >= old_len * 0.995:
        return None
    block = np.zeros(T.ne, bool)
    block[path] = True
    k = pin & ~block[T.pe]
    comp = L._components_pairs(T.nf, T.pf0[k], T.pf1[k])
    parts = np.unique(comp[F])
    if len(parts) != 2:
        return None
    new = labels.copy()
    p0 = comp == parts[0]
    share_a = np.count_nonzero(p0 & (labels == a)) / max(np.count_nonzero(p0), 1)
    la, lb = (a, b) if share_a >= 0.5 else (b, a)
    new[F & p0] = la
    new[F & ~p0] = lb
    if np.count_nonzero(new == a) < 3 or np.count_nonzero(new == b) < 3:
        return None
    return new


def border_chains(T, labels):
    return _border_chains(T, labels)


def zigzag(T, cut):
    """Share of interior seam-chain vertices where the seam turns by more than 35 degrees: grid stair steps."""
    E = np.nonzero(cut & (T.ecnt == 2))[0]
    at = {}
    for e in E.tolist():
        for v in T.ev[e].tolist():
            at.setdefault(v, []).append(e)
    n = turns = 0
    for v, es in at.items():
        if len(es) != 2:
            continue
        a = [int(x) for x in T.ev[es[0]] if x != v][0]
        b = [int(x) for x in T.ev[es[1]] if x != v][0]
        d1 = T.co[v] - T.co[a]
        d2 = T.co[b] - T.co[v]
        c = float(np.dot(d1, d2) / max(np.linalg.norm(d1) * np.linalg.norm(d2), 1e-30))
        n += 1
        turns += c < np.cos(np.radians(35))
    return turns / max(n, 1)
