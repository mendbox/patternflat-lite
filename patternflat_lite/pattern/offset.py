# SPDX-License-Identifier: GPL-3.0-or-later
"""Seam allowance (spec 5.9): polygon offset with a distance per edge, MITER or ROUND joins, and a cleanup of
self-intersections by winding numbers. Pure Python, no bpy, no numpy.

Rings: outer counter-clockwise, holes clockwise; the offset goes to the right of the direction of travel (out of
the material) on every ring. d[i] >= 0 is the distance of edge i (pts[i] -> pts[i+1])."""
import math

EPS_MERGE = 1e-6
SIN_FLAT = 1e-3


def _norm(dx, dy):
    l = math.hypot(dx, dy)
    return (dx / l, dy / l) if l > 0 else (0.0, 0.0)


def _line_x(p, d, q, e):
    """Intersection of lines p + s d and q + t e, or None when parallel."""
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-12:
        return None
    s = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return (p[0] + s * d[0], p[1] + s * d[1])


def _on_seg(x, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 0:
        return False
    t = ((x[0] - a[0]) * dx + (x[1] - a[1]) * dy) / l2
    return -1e-9 <= t <= 1 + 1e-9


def raw_offset(pts, d, join='MITER', miter_limit=2.5):
    """Step 2 of 5.9: the raw offset ring (may cross itself)."""
    n = len(pts)
    dirs = [_norm(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]) for i in range(n)]
    nr = [(t[1], -t[0]) for t in dirs]                       # right normal
    a = [(pts[i][0] + d[i] * nr[i][0], pts[i][1] + d[i] * nr[i][1]) for i in range(n)]
    b = [(pts[(i + 1) % n][0] + d[i] * nr[i][0], pts[(i + 1) % n][1] + d[i] * nr[i][1]) for i in range(n)]
    out = []
    for i in range(n):
        j = i - 1                                            # edge before vertex i
        p = pts[i]
        if d[j] == 0 and d[i] == 0:
            out.append(p)
            continue
        cr = dirs[j][0] * dirs[i][1] - dirs[j][1] * dirs[i][0]
        if cr > SIN_FLAT:                                    # left turn on a CCW ring: convex corner
            if join == 'ROUND' and d[j] == d[i]:
                a0 = math.atan2(nr[j][1], nr[j][0])
                a1 = math.atan2(nr[i][1], nr[i][0])
                while a1 < a0:
                    a1 += 2 * math.pi
                steps = max(1, int(math.ceil((a1 - a0) / math.radians(10))))
                for k in range(steps + 1):
                    t = a0 + (a1 - a0) * k / steps
                    out.append((p[0] + d[i] * math.cos(t), p[1] + d[i] * math.sin(t)))
                continue
            x = _line_x(b[j], dirs[j], a[i], dirs[i])
            lim = miter_limit * max(d[j], d[i])
            if x is not None and math.dist(x, p) <= lim:
                out.append(x)
            else:
                # clipped miter: cut the corner square to the bisector at `lim` from the vertex, so the cut line
                # never comes closer to the corner than the allowance (finding 6 of the 0.1.0 review; the chord
                # b[j] -> a[i] ran 2.6 mm past a 30 degree tip with a 10 mm allowance)
                u = _norm(nr[j][0] + nr[i][0], nr[j][1] + nr[i][1])
                if u == (0.0, 0.0):
                    u = _norm(dirs[j][0] - dirs[i][0], dirs[j][1] - dirs[i][1])
                cj = dirs[j][0] * u[0] + dirs[j][1] * u[1]
                ci = -(dirs[i][0] * u[0] + dirs[i][1] * u[1])
                hj = (b[j][0] - p[0]) * u[0] + (b[j][1] - p[1]) * u[1]
                hi = (a[i][0] - p[0]) * u[0] + (a[i][1] - p[1]) * u[1]
                if cj > 1e-9 and ci > 1e-9 and hj <= lim and hi <= lim:
                    sj = (lim - hj) / cj
                    si = (lim - hi) / ci
                    out.append((b[j][0] + sj * dirs[j][0], b[j][1] + sj * dirs[j][1]))
                    out.append((a[i][0] - si * dirs[i][0], a[i][1] - si * dirs[i][1]))
                else:                                        # bevel / step
                    out.append(b[j])
                    out.append(a[i])
        elif cr < -SIN_FLAT:                                 # right turn: concave
            # spec 5.9 puts b, p, a here always. On a shallow concave turn that spike is nearly two antiparallel
            # segments on top of each other, which the cleanup cannot resolve numerically (2000-point test).
            # Deviation: take the intersection of the two lines when it lies within both offset segments
            # (then it is near p); keep the three points on a sharp concave corner (narrow notches of the outline), as the spec says.
            x = _line_x(b[j], dirs[j], a[i], dirs[i])
            if x is not None and _on_seg(x, a[j], b[j]) and _on_seg(x, a[i], b[i]):
                out.append(x)
            else:
                out.append(b[j])
                out.append(p)
                out.append(a[i])
        else:                                                # straight on
            if d[j] == d[i]:
                out.append(a[i])
            else:
                out.append(b[j])
                out.append(a[i])
    # drop duplicates in a row
    clean = []
    for q in out:
        if not clean or math.dist(q, clean[-1]) > EPS_MERGE:
            clean.append(q)
    if len(clean) > 1 and math.dist(clean[0], clean[-1]) <= EPS_MERGE:
        clean.pop()
    return clean


def _segments(rings):
    segs = []
    for r in rings:
        n = len(r)
        for i in range(n):
            a, b = r[i], r[(i + 1) % n]
            if math.dist(a, b) > EPS_MERGE:
                segs.append((a, b))
    return segs


class _YGrid:
    def __init__(self, segs, cell):
        self.cell = cell
        self.rows = {}
        for k, (a, b) in enumerate(segs):
            y0, y1 = sorted((a[1], b[1]))
            for gy in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                self.rows.setdefault(gy, []).append(k)
        self.segs = segs

    def winding(self, p):
        """Winding number of the closed rings around p (crossing number with direction, ray to +x)."""
        w = 0
        x, y = p
        for k in self.rows.get(int(math.floor(y / self.cell)), ()):
            a, b = self.segs[k]
            if a[1] <= y < b[1] or b[1] <= y < a[1]:
                t = (y - a[1]) / (b[1] - a[1])
                if a[0] + t * (b[0] - a[0]) > x:
                    w += 1 if b[1] > a[1] else -1
        return w


def _split(segs, cell):
    """All segments split at every crossing with another (uniform grid)."""
    grid = {}
    for k, (a, b) in enumerate(segs):
        for gx in range(int(math.floor(min(a[0], b[0]) / cell)), int(math.floor(max(a[0], b[0]) / cell)) + 1):
            for gy in range(int(math.floor(min(a[1], b[1]) / cell)), int(math.floor(max(a[1], b[1]) / cell)) + 1):
                grid.setdefault((gx, gy), []).append(k)
    cuts = [[0.0, 1.0] for _ in segs]
    seen = set()
    for ids in grid.values():
        for u in range(len(ids)):
            for v in range(u + 1, len(ids)):
                i, j = ids[u], ids[v]
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                (p, q), (r, s) = segs[i], segs[j]
                d1 = (q[0] - p[0], q[1] - p[1])
                d2 = (s[0] - r[0], s[1] - r[1])
                den = d1[0] * d2[1] - d1[1] * d2[0]
                if abs(den) < 1e-14:
                    # parallel: on one line, cut each at the other's ends (collinear overlap)
                    l1 = d1[0] * d1[0] + d1[1] * d1[1]
                    l2 = d2[0] * d2[0] + d2[1] * d2[1]
                    if l1 <= 0 or l2 <= 0 or abs((r[0] - p[0]) * d1[1] - (r[1] - p[1]) * d1[0]) > 1e-9 * math.sqrt(l1):
                        continue
                    for q_ in (r, s):
                        t = ((q_[0] - p[0]) * d1[0] + (q_[1] - p[1]) * d1[1]) / l1
                        if 0 < t < 1:
                            cuts[i].append(t)
                    for q_ in (p, q):
                        t = ((q_[0] - r[0]) * d2[0] + (q_[1] - r[1]) * d2[1]) / l2
                        if 0 < t < 1:
                            cuts[j].append(t)
                    continue
                t = ((r[0] - p[0]) * d2[1] - (r[1] - p[1]) * d2[0]) / den
                w = ((r[0] - p[0]) * d1[1] - (r[1] - p[1]) * d1[0]) / den
                if -1e-12 <= t <= 1 + 1e-12 and -1e-12 <= w <= 1 + 1e-12:
                    cuts[i].append(min(max(t, 0.0), 1.0))
                    cuts[j].append(min(max(w, 0.0), 1.0))
    out = []
    for (a, b), ts in zip(segs, cuts):
        ts = sorted(set(round(t, 12) for t in ts))
        pts = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in ts]
        for k in range(len(pts) - 1):
            if math.dist(pts[k], pts[k + 1]) > EPS_MERGE:
                out.append((pts[k], pts[k + 1]))
    return out


def _key(p):
    return (round(p[0] / 1e-5), round(p[1] / 1e-5))


def cleanup(raw_rings, cell=5.0):
    """Step 3 of 5.9. -> list of rings (outer CCW first, holes CW), or None when the rings cannot be closed."""
    segs = _segments(raw_rings)
    if not segs:
        return None
    grid = _YGrid(segs, cell)
    parts = _split(segs, cell)
    keep = []
    eps = 1e-4
    # collinear overlaps: one copy of equal segments, opposite pairs cancel
    cnt = {}
    for a, b in parts:
        ka, kb = _key(a), _key(b)
        cnt[(ka, kb)] = cnt.get((ka, kb), 0) + 1
    uniq = []
    done = set()
    for a, b in parts:
        ka, kb = _key(a), _key(b)
        if (ka, kb) in done:
            continue
        done.add((ka, kb))
        if cnt[(ka, kb)] - cnt.get((kb, ka), 0) > 0:
            uniq.append((a, b))
    parts = uniq
    for a, b in parts:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = _norm(b[0] - a[0], b[1] - a[1])
        left = grid.winding((mx - dy * eps, my + dx * eps))
        right = grid.winding((mx + dy * eps, my - dx * eps))
        if left >= 1 and right <= 0:
            keep.append((a, b))
    starts = {}
    for k, (a, b) in enumerate(keep):
        starts.setdefault(_key(a), []).append(k)
    used = set()
    rings = []
    for k0 in range(len(keep)):
        if k0 in used:
            continue
        ring = []
        k = k0
        ok = False
        for _ in range(len(keep) + 1):
            used.add(k)
            a, b = keep[k]
            ring.append(a)
            if _key(b) == _key(keep[k0][0]) and len(ring) > 2:
                ok = True
                break
            nx = [m for m in starts.get(_key(b), ()) if m not in used]
            if not nx:
                break
            if len(nx) > 1:                                  # fork: sharpest left turn
                din = math.atan2(b[1] - a[1], b[0] - a[0])
                def turn(m):
                    c = keep[m][1]
                    t = math.atan2(c[1] - b[1], c[0] - b[0]) - din
                    return -((t + math.pi) % (2 * math.pi))
                nx.sort(key=turn)
            k = nx[0]
        if not ok:
            return None
        rings.append(ring)
    from .geom2d import signed_area
    rings.sort(key=lambda r: -signed_area(r))
    return rings


def allowance(rings, dists, join='MITER', miter_limit=2.5):
    """Rings of one piece (outer CCW, holes CW) and per-ring lists of edge distances -> (cut rings, warning).
    All distances 0: the cut line is the seam line (spec 5.9 point 5)."""
    if all(x == 0 for d in dists for x in d):
        return [list(r) for r in rings], None
    raw = [raw_offset(r, d, join, miter_limit) for r, d in zip(rings, dists)]
    try:
        out = cleanup(raw)
    except (ValueError, ZeroDivisionError):
        out = None
    if out is None:
        from .geom2d import signed_area
        return [r for r in raw if abs(signed_area(r)) > 0], "allowance outline was simplified"
    return out, None
