# SPDX-License-Identifier: GPL-3.0-or-later
"""Piece numbers, names and mirror / identical pairs (spec 5.10). Pure Python, no bpy, no numpy."""
import math

from . import geom2d

AXES = {'Z': (0, 0, 1), '-Z': (0, 0, -1), 'Y': (0, 1, 0), '-Y': (0, -1, 0), 'X': (1, 0, 0), '-X': (-1, 0, 0)}


def order(items, up_axis='Z'):
    """items: list of (object name, centre (x, y, z) in world mm). -> list of indices in numbering order:
    object name, height of the centre along the up axis (top first), then X, then Y."""
    u = AXES.get(up_axis, (0, 0, 1))

    def key(i):
        name, c = items[i]
        h = c[0] * u[0] + c[1] * u[1] + c[2] * u[2]
        return (name, -round(h, 6), round(c[0], 6), round(c[1], 6), i)
    return sorted(range(len(items)), key=key)


def names(objs, mats):
    """objs: object name per piece (in numbering order); mats: dominant material name per piece or None
    (None when the object has fewer than 2 materials). -> name per piece."""
    count = {}
    for o in objs:
        count[o] = count.get(o, 0) + 1
    seen = {}
    out = []
    for o, m in zip(objs, mats):
        seen[o] = seen.get(o, 0) + 1
        n = o if count[o] == 1 else "%s.%d" % (o, seen[o])
        if m:
            n += " - " + m
        out.append(n)
    return out


def _resample(ring, n):
    """n points evenly spaced along the closed ring."""
    L = geom2d.ring_length(ring)
    if L <= 0:
        return [ring[0]] * n
    out = []
    m = len(ring)
    i, acc = 0, 0.0
    seg = math.dist(ring[0], ring[1 % m])
    for k in range(n):
        s = L * k / n
        while acc + seg < s and i < m - 1:
            acc += seg
            i += 1
            seg = math.dist(ring[i], ring[(i + 1) % m])
        t = (s - acc) / seg if seg > 0 else 0.0
        out.append(geom2d.point_along(ring[i], ring[(i + 1) % m], min(max(t, 0.0), 1.0)))
    return out


def signature(rings, n=128):
    """Area, perimeter and radial profile (centroid distances at n even steps along the outer outline), plus the
    number of holes and their total area. rings: outer ring, or [outer, hole, ...]."""
    if rings and not isinstance(rings[0][0], (int, float)):
        ring, holes = rings[0], rings[1:]
    else:
        ring, holes = rings, []
    a = abs(geom2d.signed_area(ring))
    cx, cy = geom2d.centroid(ring)
    prof = [math.hypot(x - cx, y - cy) for x, y in _resample(ring, n)]
    return dict(area=a, perim=geom2d.ring_length(ring), prof=prof, holes=len(holes),
                hole_area=sum(abs(geom2d.signed_area(h)) for h in holes))


def _match(p, q):
    """Smallest RMS difference of profile q against p over all cyclic shifts."""
    n = len(p)
    best = float('inf')
    for s in range(n):
        d = 0.0
        for k in range(n):
            e = p[k] - q[(k + s) % n]
            d += e * e
            if d >= best * best * n:
                break
        best = min(best, math.sqrt(d / n))
    return best


def same_shape(a, b, tol=0.015):
    """-> None, 'same' or 'mirrored' (spec 5.10). a, b: signature()."""
    if a['area'] <= 0 or b['area'] <= 0:
        return None
    if abs(a['area'] - b['area']) > 0.03 * max(a['area'], b['area']):
        return None
    if abs(a['perim'] - b['perim']) > 0.02 * max(a['perim'], b['perim']):
        return None
    # a twin with other holes is not a twin (finding 19: Pairs = One would not draw it)
    if a.get('holes', 0) != b.get('holes', 0):
        return None
    if abs(a.get('hole_area', 0.0) - b.get('hole_area', 0.0)) > 0.03 * max(a.get('hole_area', 0.0), b.get('hole_area', 0.0)):
        return None
    lim = tol * math.sqrt(a['area'])
    fwd = _match(a['prof'], b['prof'])
    if fwd <= lim:
        return 'same'
    rev = _match(a['prof'], b['prof'][::-1])
    if rev <= lim:
        return 'mirrored'
    return None


def pairs(rings):
    """rings: dict id -> outer seam ring (points, counter-clockwise), or id -> [outer ring, hole rings...]. -> dict id -> dict(group=lowest id of the
    group, count=N, twin=(other id, 'same'|'mirrored') or None). The first piece of a group is the reference;
    every other member is compared with it."""
    ids = sorted(rings)
    sig = {i: signature(rings[i]) for i in ids}
    group = {}
    rel = {}
    for i in ids:
        if i in group:
            continue
        group[i] = i
        rel[i] = None
        for j in ids:
            if j <= i or j in group:
                continue
            m = same_shape(sig[i], sig[j])
            if m:
                group[j] = i
                rel[j] = m
    count = {}
    for i in ids:
        count[group[i]] = count.get(group[i], 0) + 1
    out = {}
    for i in ids:
        g = group[i]
        if g != i:
            twin = (g, rel[i])
        else:
            others = [j for j in ids if group[j] == i and j != i]
            twin = (others[0], rel[others[0]]) if others else None
        out[i] = dict(group=g, count=count[g], twin=twin, mirrored=bool(twin and twin[1] == 'mirrored'))
    return out
