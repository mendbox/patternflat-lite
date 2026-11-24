# SPDX-License-Identifier: GPL-3.0-or-later
"""Overview views of the model (spec 6.4): orthographic views with the pieces in light colours and their
numbers, drawn in pure Python (no bpy, no numpy). Fill mode: front faces painted far to near (painter's
algorithm) with seam and crease lines in the same order, so hidden lines are mostly covered. Line mode (more
than OVERVIEW_FILL_MAX_TRIS triangles): back faces dropped, lines only, hidden lines not removed.

model: dict(verts=[(x, y, z) mm], tris=[(a, b, c)], piece=[id per tri, 0 = none], seams=[(a, b)],
creases=[(a, b)])."""
import math

# right, up, view direction (spec 6.4: FRONT looks along +Y, RIGHT along -X, LEFT along +X, TOP along -Z)
VIEWS = {
    'FRONT': ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
    'BACK': ((-1, 0, 0), (0, 0, 1), (0, -1, 0)),
    'RIGHT': ((0, 1, 0), (0, 0, 1), (-1, 0, 0)),
    'LEFT': ((0, -1, 0), (0, 0, 1), (1, 0, 0)),
    'TOP': ((1, 0, 0), (0, 1, 0), (0, 0, -1)),
}
ORDER = ('FRONT', 'BACK', 'LEFT', 'RIGHT', 'TOP')
PALETTE = ((0.90, 0.30, 0.25), (0.25, 0.55, 0.90), (0.30, 0.70, 0.35), (0.95, 0.65, 0.15), (0.60, 0.35, 0.80),
           (0.15, 0.70, 0.70), (0.85, 0.40, 0.65), (0.55, 0.55, 0.20), (0.40, 0.40, 0.75), (0.80, 0.50, 0.30),
           (0.35, 0.60, 0.55), (0.70, 0.25, 0.45))


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def tint(pid, shade=1.0):
    if not pid:
        r, g, b = 0.85, 0.85, 0.85
    else:
        c = PALETTE[(pid - 1) % len(PALETTE)]
        r, g, b = (1 + (x - 1) * 0.45 for x in c)
    return "#%02x%02x%02x" % tuple(int(max(0, min(1, x * shade)) * 255) for x in (r, g, b))


def view(model, name, x0, y0, x1, y1, fill=True):
    """Primitives of one view fitted into the cell (x0, y0)-(x1, y1) (mm on the page). -> list of prims."""
    R, U, D = VIEWS[name]
    V = model['verts']
    T = model['tris']
    if not V or not T:
        return []
    ab = [(_dot(v, R), _dot(v, U)) for v in V]
    xs = [p[0] for p in ab]
    ys = [p[1] for p in ab]
    w = max(xs) - min(xs) or 1.0
    h = max(ys) - min(ys) or 1.0
    head = 6.0
    s = min((x1 - x0) / w, (y1 - y0 - head) / h) * 0.95
    cx = (x0 + x1) / 2 - s * (max(xs) + min(xs)) / 2
    cy = (y0 + y1 - head) / 2 - s * (max(ys) + min(ys)) / 2
    P = [(cx + s * a, cy + s * b) for a, b in ab]
    depth = [_dot(v, D) for v in V]
    items = []                                   # (depth, order, prim)
    front = []
    tri_d = []
    for k, (a, b, c) in enumerate(T):
        n = _cross(_sub(V[b], V[a]), _sub(V[c], V[a]))
        ln = math.sqrt(_dot(n, n)) or 1.0
        f = -_dot(n, D) / ln                     # > 0: faces the viewer
        front.append(f > 1e-6)
        d = (depth[a] + depth[b] + depth[c]) / 3
        tri_d.append(d)
        if fill and f > 1e-6:
            items.append((d, 0, ('poly', [P[a], P[b], P[c]], True, 'ovfill', tint(model['piece'][k], 0.8 + 0.2 * f))))
    edge_tris = {}
    for k, (a, b, c) in enumerate(T):
        for e in ((a, b), (b, c), (c, a)):
            edge_tris.setdefault((min(e), max(e)), []).append(k)

    def lines(pairs, layer):
        for a, b in pairs:
            ts = edge_tris.get((min(a, b), max(a, b)), ())
            vis = [k for k in ts if front[k]]
            if not vis:
                continue
            d = min(tri_d[k] for k in vis) - 1e-6
            items.append((d, 1, ('poly', [P[a], P[b]], False, layer)))
    lines(model.get('creases', ()), 'ovcrease')
    lines(model.get('seams', ()), 'ovline')
    items.sort(key=lambda t: (-t[0], t[1]))
    out = [t[2] for t in items]
    # piece numbers: the front triangle of every piece nearest to the piece's centre
    cen = {}
    for k, (a, b, c) in enumerate(T):
        pid = model['piece'][k]
        if not pid:
            continue
        m = tuple((V[a][i] + V[b][i] + V[c][i]) / 3 for i in range(3))
        acc = cen.setdefault(pid, [0.0, 0.0, 0.0, 0])
        for i in range(3):
            acc[i] += m[i]
        acc[3] += 1
    best = {}
    for k, (a, b, c) in enumerate(T):
        pid = model['piece'][k]
        if not pid or not front[k]:
            continue
        acc = cen[pid]
        m = tuple((V[a][i] + V[b][i] + V[c][i]) / 3 for i in range(3))
        d = sum((m[i] - acc[i] / acc[3]) ** 2 for i in range(3))
        if pid not in best or d < best[pid][0]:
            best[pid] = (d, ((P[a][0] + P[b][0] + P[c][0]) / 3, (P[a][1] + P[b][1] + P[c][1]) / 3))
    for pid in sorted(best):
        x, y = best[pid][1]
        out.append(('text', x, y, str(pid), 8, 0, 'label', 'middle', True))
    out.append(('text', (x0 + x1) / 2, y1 - 2.5, name.title() + " view", 7, 0, 'label', 'middle', True))
    return out


def cells(n, x0, y0, x1, y1):
    """One cell, two side by side, or a 2 x 2 grid (top row first)."""
    if n <= 1:
        return [(x0, y0, x1, y1)]
    if n == 2:
        xm = (x0 + x1) / 2
        return [(x0, y0, xm - 2, y1), (xm + 2, y0, x1, y1)]
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    out = [(x0, ym + 2, xm - 2, y1), (xm + 2, ym + 2, x1, y1), (x0, y0, xm - 2, ym - 2), (xm + 2, y0, x1, ym - 2)]
    return out[:n] if n <= 4 else out


def views(model, names, x0, y0, x1, y1, fill_max=20000):
    """All requested views in the area. -> (prims, line_mode)."""
    names = [n for n in ORDER if n in names][:4] or ['FRONT']
    fill = len(model['tris']) <= fill_max
    out = []
    for n, c in zip(names, cells(len(names), x0, y0, x1, y1)):
        out += view(model, n, *c, fill=fill)
    return out, not fill
