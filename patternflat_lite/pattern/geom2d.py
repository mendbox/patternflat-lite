# SPDX-License-Identifier: GPL-3.0-or-later
"""Plain 2D geometry for patterns. No bpy, no numpy: runs under python3 and inside Blender.
Points are (x, y) tuples in millimetres, y up. PROTOTYPE subset: area, length, RDP, self-intersection."""
import math


def signed_area(pts):
    """Shoelace area of a closed ring; > 0 for counter-clockwise."""
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def ring_length(pts, closed=True):
    n = len(pts)
    m = n if closed else n - 1
    return sum(math.hypot(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1]) for i in range(m))


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def rdp(pts, tol, keep=None):
    """Ramer-Douglas-Peucker on an open polyline; indices in `keep` always stay. Returns kept indices."""
    n = len(pts)
    if n < 3:
        return list(range(n))
    keep = set(keep or ())
    out = {0, n - 1} | keep
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        ln = math.hypot(dx, dy)
        best, bi = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / ln if ln > 0 else math.hypot(px - ax, py - ay)
            if i in keep:
                d = float('inf')
            if d > best:
                best, bi = d, i
        if best > tol:
            out.add(bi)
            stack.append((a, bi))
            stack.append((bi, b))
    return sorted(out)


def _orient(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def segments_cross(p, q, r, s, eps=1e-9):
    """Proper crossing of segments pq and rs (touching at an end or collinear overlap does not count)."""
    d1 = _orient(r[0], r[1], s[0], s[1], p[0], p[1])
    d2 = _orient(r[0], r[1], s[0], s[1], q[0], q[1])
    d3 = _orient(p[0], p[1], q[0], q[1], r[0], r[1])
    d4 = _orient(p[0], p[1], q[0], q[1], s[0], s[1])
    sc1 = max(abs(s[0] - r[0]), abs(s[1] - r[1]), 1e-30)
    sc2 = max(abs(q[0] - p[0]), abs(q[1] - p[1]), 1e-30)
    e1 = eps * sc1
    e2 = eps * sc2
    return ((d1 > e1 and d2 < -e1) or (d1 < -e1 and d2 > e1)) and ((d3 > e2 and d4 < -e2) or (d3 < -e2 and d4 > e2))


def self_intersections(rings, cell=5.0, limit=50):
    """Crossings between the segments of a piece's closed rings (outer + holes), uniform grid of `cell` mm.
    Neighbouring segments of one ring are skipped. Returns a list of crossing points (at most `limit`)."""
    segs = []
    for ri, ring in enumerate(rings):
        n = len(ring)
        for i in range(n):
            segs.append((ri, i, n, ring[i], ring[(i + 1) % n]))
    grid = {}
    for k, (_, _, _, a, b) in enumerate(segs):
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        for gx in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
            for gy in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                grid.setdefault((gx, gy), []).append(k)
    seen = set()
    out = []
    for ids in grid.values():
        m = len(ids)
        for u in range(m):
            for v in range(u + 1, m):
                i, j = ids[u], ids[v]
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                ri, ii, n, a, b = segs[i]
                rj, jj, _, c, d = segs[j]
                if ri == rj and (abs(ii - jj) <= 1 or abs(ii - jj) == n - 1):
                    continue
                if segments_cross(a, b, c, d):
                    out.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
                    if len(out) >= limit:
                        return out
    return out


def point_along(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def left_normal(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1.0
    return (-dy / ln, dx / ln)


def point_in_rings(p, rings):
    """Even-odd test against all rings (outer + holes)."""
    x, y = p
    inside = False
    for r in rings:
        n = len(r)
        for i in range(n):
            a, b = r[i], r[(i + 1) % n]
            if (a[1] > y) != (b[1] > y):
                if x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
                    inside = not inside
    return inside


def dist_point_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = 0.0 if l2 <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def centroid(pts):
    """Area centroid of a closed ring (vertex mean when the area is zero)."""
    a = signed_area(pts)
    n = len(pts)
    if abs(a) < 1e-12:
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    cx = cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        c = x0 * y1 - x1 * y0
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    return (cx / (6 * a), cy / (6 * a))


def convex_hull(pts):
    """Monotone chain, counter-clockwise, no repeated end point."""
    P = sorted(set((float(x), float(y)) for x, y in pts))
    if len(P) < 3:
        return P

    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and _orient(h[-2][0], h[-2][1], h[-1][0], h[-1][1], p[0], p[1]) <= 0:
                h.pop()
            h.append(p)
        return h
    lo, up = half(P), half(P[::-1])
    return lo[:-1] + up[:-1]


def min_area_rect_angle(pts):
    """Angle (radians) that turns the minimum-area bounding rectangle (rotating calipers over the convex hull)
    so that its long side is horizontal."""
    h = convex_hull(pts)
    if len(h) < 3:
        return 0.0
    best = None
    for i in range(len(h)):
        a, b = h[i], h[(i + 1) % len(h)]
        t = math.atan2(b[1] - a[1], b[0] - a[0])
        c, s = math.cos(-t), math.sin(-t)
        xs = [p[0] * c - p[1] * s for p in h]
        ys = [p[0] * s + p[1] * c for p in h]
        w, hh = max(xs) - min(xs), max(ys) - min(ys)
        area = w * hh
        if best is None or area < best[0] - 1e-9:
            best = (area, -t if w >= hh else -t + math.pi / 2)
    return best[1]
