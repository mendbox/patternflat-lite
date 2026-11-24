# SPDX-License-Identifier: GPL-3.0-or-later
"""The 10 procedural test pieces of spec 9.2 (sizes in mm, scene unit 1 BU = 1 mm: scale_length = 0.001).

    make(name, seams=False) -> object     names: FIXTURES
seams=False: no seams at all (variant A, automatic seams). seams=True: variant B, seams a pattern maker would set
(generatrix cut on 4, 5, 7; see SEAMS_B). Runs inside Blender."""
import math

import bmesh
import bpy

FIXTURES = ("helmet", "pauldron", "chest", "bracer", "greave", "mask", "horn", "gauntlet", "sharp1", "sharp2")
KIND = dict(helmet="N", pauldron="N", chest="N", bracer="D", greave="D", mask="N", horn="D", gauntlet="mixed",
            sharp1="N", sharp2="N")
SEAMS_B = dict(
    helmet="sagittal midline + ring at 50 deg latitude + visor joint",
    pauldron="ridge meridian + flange joint",
    chest="vertical midline",
    bracer="one generatrix",
    greave="the two creases between half-cone and flat back",
    mask=None,
    horn="one generatrix (outer side of the bend)",
    gauntlet="one generatrix on the cylinder (plates: none)",
    sharp1=None,
    sharp2=None,
)


def scene_mm():
    us = bpy.context.scene.unit_settings
    us.system = 'METRIC'
    us.scale_length = 0.001
    us.length_unit = 'MILLIMETERS'


def build(name, verts, faces, seam_pairs=()):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    if seam_pairs:
        want = {tuple(sorted(p)) for p in seam_pairs}
        for e in me.edges:
            if tuple(sorted(e.vertices)) in want:
                e.use_seam = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


class Grid:
    """Vertex grid (i around, j along) with optional wrap in i; faces skipped by `keep(i, j)`."""

    def __init__(self, pt, ni, nj, wrap=False):
        self.ni, self.nj, self.wrap = ni, nj, wrap
        self.verts = []
        self.idx = {}
        for j in range(nj + 1):
            for i in range(ni if wrap else ni + 1):
                self.idx[i, j] = len(self.verts)
                self.verts.append(pt(i, j))

    def v(self, i, j):
        return self.idx[(i % self.ni) if self.wrap else i, j]

    def faces(self, keep=lambda i, j: True):
        out = []
        for j in range(self.nj):
            for i in range(self.ni):
                if keep(i, j):
                    out.append((self.v(i, j), self.v(i + 1, j), self.v(i + 1, j + 1), self.v(i, j + 1)))
        return out

    def line_i(self, i, j0=0, j1=None):
        j1 = self.nj if j1 is None else j1
        return [(self.v(i, j), self.v(i, j + 1)) for j in range(j0, j1)]

    def line_j(self, j, i0=0, i1=None):
        i1 = self.ni if i1 is None else i1
        return [(self.v(i, j), self.v(i + 1, j)) for i in range(i0, i1)]


def _pole(g, top, j):
    """Triangle fan closing the grid row j at vertex `top`."""
    n = len(g.verts)
    g.verts.append(top)
    return n, [(g.v(i, j), g.v(i + 1, j), n) for i in range(g.ni)]


def helmet(seams):
    R, ni, nj = 140.0, 48, 16
    lat_max = math.radians(90 - 90 / (nj + 1))
    def pt(i, j):
        lon = 2 * math.pi * i / ni
        lat = lat_max * j / nj
        return (R * math.cos(lat) * math.cos(lon), R * math.cos(lat) * math.sin(lon), R * math.sin(lat))
    g = Grid(pt, ni, nj, wrap=True)
    front = 36                                   # lon = 270 deg: -Y is the front
    hole_j = 6                                   # lat ~ 33 deg
    def keep(i, j):
        return not (abs(i + 0.5 - front) <= 5 and j < hole_j)
    faces = g.faces(keep)
    top, fan = _pole(g, (0, 0, R), nj)
    faces += fan
    # visor: from the top edge of the face hole, 3 rows outward and down
    vis = []
    for k in range(1, 4):
        row = []
        for i in range(front - 5, front + 6):
            x, y, z = g.verts[g.v(i, hole_j)]
            r = math.hypot(x, y)
            row.append(len(g.verts))
            g.verts.append((x + x / r * 15 * k, y + y / r * 15 * k, z - 4 * k))
        vis.append(row)
    base = [g.v(i, hole_j) for i in range(front - 5, front + 6)]
    rows = [base] + vis
    for k in range(3):
        for t in range(10):
            faces.append((rows[k][t], rows[k + 1][t], rows[k + 1][t + 1], rows[k][t + 1]))
    sp = []
    if seams:
        sp += g.line_i(front, hole_j, nj) + [(g.v(front, nj), top)]
        sp += g.line_i(front - 24, 0, nj) + [(g.v(front - 24, nj), top)]
        sp += g.line_j(9)                                          # lat ~ 50 deg
        sp += [(base[t], base[t + 1]) for t in range(10)]          # visor joint
    return build("helmet", g.verts, faces, sp)


def pauldron(seams):
    a, b, c = 110.0, 180.0, 100.0
    ni, nj = 32, 14
    th_max = math.radians(90 - 90 / (nj + 1))
    def pt(i, j):
        ph = math.pi * i / ni
        th = th_max * j / nj
        return (a * math.cos(ph) * math.cos(th), b * math.sin(ph) * math.cos(th), c * math.sin(th))
    g = Grid(pt, ni, nj)
    faces = g.faces()
    top, fan = _pole(g, (0, 0, c), nj)
    faces += [(g.v(i, nj), g.v(i + 1, nj), top) for i in range(ni)]
    # rolled edge: 3 rows below the rim, outward and down
    rows = [[g.v(i, 0) for i in range(ni + 1)]]
    for k in range(1, 4):
        row = []
        for i in range(ni + 1):
            ph = math.pi * i / ni
            nx, ny = math.cos(ph) / a, math.sin(ph) / b
            nl = math.hypot(nx, ny)
            x, y, _ = g.verts[g.v(i, 0)]
            row.append(len(g.verts))
            g.verts.append((x + nx / nl * 5 * k, y + ny / nl * 5 * k, -5.0 * k))
        rows.append(row)
    for k in range(3):
        for i in range(ni):
            faces.append((rows[k + 1][i], rows[k + 1][i + 1], rows[k][i + 1], rows[k][i]))
    sp = []
    if seams:
        sp += g.line_i(ni // 2) + [(g.v(ni // 2, nj), top)]
        sp += g.line_j(0)
    return build("pauldron", g.verts, faces, sp)


def chest(seams):
    Rc, W, H, ni, nj = 300.0, 350.0, 300.0, 36, 30
    span = W / Rc
    def pt(i, j):
        u, v = i / ni - 0.5, j / nj - 0.5
        r = Rc + 25 * math.cos(math.pi * u) * math.cos(math.pi * v)
        ang = -math.pi / 2 + span * u
        return (r * math.cos(ang), r * math.sin(ang) + Rc, H * (v + 0.5))
    g = Grid(pt, ni, nj)
    sp = g.line_i(ni // 2) if seams else []
    return build("chest", g.verts, g.faces(), sp)


def frustum(name, r0, r1, length, ni, nj, seams):
    def pt(i, j):
        t = j / nj
        r = r0 + (r1 - r0) * t
        ang = 2 * math.pi * i / ni
        return (r * math.cos(ang), r * math.sin(ang), length * t)
    g = Grid(pt, ni, nj, wrap=True)
    sp = g.line_i(0) if seams else []
    return build(name, g.verts, g.faces(), sp)


def bracer(seams):
    return frustum("bracer", 80.0, 60.0, 200.0, 48, 20, seams)


def greave(seams):
    r0, r1, Lz, nc, nb, nj = 90.0, 50.0, 400.0, 24, 10, 40
    ni = nc + nb
    def pt(i, j):
        t = j / nj
        r = r0 + (r1 - r0) * t
        if i <= nc:                                   # front half-cone, y <= 0
            ang = math.pi + math.pi * i / nc
            return (r * math.cos(ang), r * math.sin(ang), Lz * t)
        s = (i - nc) / nb                             # flat back, y = 0, from x = r back to x = -r
        return (r - 2 * r * s, 0.0, Lz * t)
    g = Grid(pt, ni, nj, wrap=True)
    sp = (g.line_i(0) + g.line_i(nc)) if seams else []
    return build("greave", g.verts, g.faces(), sp)


def mask(seams):
    R, W, H, ni, nj = 150.0, 120.0, 160.0, 30, 40
    def pt(i, j):
        lon = (i / ni - 0.5) * W / R
        lat = (j / nj - 0.5) * H / R
        return (R * math.cos(lat) * math.sin(lon), -R * math.cos(lat) * math.cos(lon), R * math.sin(lat))
    g = Grid(pt, ni, nj)
    def keep(i, j):
        x = ((i + 0.5) / ni - 0.5) * W
        y = ((j + 0.5) / nj - 0.5) * H
        for ex in (-28.0, 28.0):
            if ((x - ex) / 17) ** 2 + ((y - 22) / 10) ** 2 < 1:
                return False
        return True
    return build("mask", g.verts, g.faces(keep), [])


def horn(seams):
    Ra, Lh, r0, ni, nj = 200.0, 250.0, 40.0, 32, 40
    def frame(s):
        a = s / Ra
        C = (Ra * (1 - math.cos(a)), 0.0, Ra * math.sin(a))
        n = (math.cos(a), 0.0, -math.sin(a))          # towards the outside of the bend... (away from centre)
        n = (-n[0], 0.0, -n[2])
        return C, n, (0.0, 1.0, 0.0)
    def pt(i, j):
        s = Lh * j / (nj + 1)
        C, n, bb = frame(s)
        r = r0 * (1 - s / Lh)
        ang = 2 * math.pi * i / ni
        return tuple(C[k] + r * (math.cos(ang) * n[k] + math.sin(ang) * bb[k]) for k in range(3))
    g = Grid(pt, ni, nj, wrap=True)
    faces = g.faces()
    tipC, _, _ = frame(Lh)
    top, fan = _pole(g, tipC, nj)
    faces += fan
    sp = (g.line_i(0) + [(g.v(0, nj), top)]) if seams else []
    return build("horn", g.verts, faces, sp)


def gauntlet(seams):
    R, Lz, ni, nj = 90.0, 150.0, 60, 15
    def pt(i, j):
        ang = 2 * math.pi * i / ni
        return (R * math.cos(ang), R * math.sin(ang), Lz * j / nj)
    g = Grid(pt, ni, nj, wrap=True)
    verts = list(g.verts)
    faces = g.faces()
    sp = g.line_i(15) if seams else []
    for k in range(3):                       # three stepped plates over the back of the hand
        r = R + 6 + 4 * k
        z0 = Lz + 5 + 32 * k
        pi_, pj = 16, 4
        def ppt(i, j, r=r, z0=z0):
            ang = -math.pi / 2 + math.radians(120) * (i / pi_ - 0.5)
            return (r * math.cos(ang), r * math.sin(ang), z0 + 40 * j / pj)
        pg = Grid(ppt, pi_, pj)
        off = len(verts)
        verts += pg.verts
        faces += [tuple(x + off for x in f) for f in pg.faces()]
    return build("gauntlet", verts, faces, sp)


def sharp1(seams):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=100.0)
    bmesh.ops.bevel(bm, geom=list(bm.edges) + list(bm.verts), offset=5.0, offset_type='OFFSET', segments=4,
                    profile=0.5, affect='EDGES', clamp_overlap=True)
    me = bpy.data.meshes.new("sharp1")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("sharp1", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def sharp2(seams):
    n = 40
    def pt(i, j):
        x, y = 200 * (i / n - 0.5), 200 * (j / n - 0.5)
        return (x, y, 40 * (x * x - y * y) / 100 ** 2)
    g = Grid(pt, n, n)
    return build("sharp2", g.verts, g.faces(), [])


def showcase(seams):
    """Marketing model, not one of the 10 test FIXTURES: an original open-face helmet (T-shaped face opening, brow
    ridge, cheek guards, flared neck guard). Smooth grid, about 2.9k faces."""
    ni, nj = 80, 36
    lat0, lat1 = math.radians(-42), math.radians(88)
    front = ni * 3 // 4                          # lon = 270 deg: -Y is the front

    def dlon(lon):                              # signed angle from the front meridian, degrees
        return (math.degrees(lon) - 270 + 180) % 360 - 180

    def pt(i, j):
        lon = 2 * math.pi * i / ni
        lat = lat0 + (lat1 - lat0) * j / nj
        back = 0.5 + 0.5 * math.sin(lon)        # 1 at the back, 0 at the face
        s = max(-lat, 0.0) / -lat0
        flare = 1 + (0.06 + 0.20 * back) * s * s
        h = math.cos(lat) * flare
        z = (120 if lat >= 0 else 112) * math.sin(lat)
        x, y = 100 * h * math.cos(lon), 118 * h * math.sin(lon)
        d, la = dlon(lon), math.degrees(lat)
        bump = 8 * math.exp(-((la - 17) / 4.5) ** 2) * math.exp(-(d / 55) ** 2)             # brow ridge
        bump += 7 * math.exp(-((la + 14) / 10) ** 2) * math.exp(-((abs(d) - 32) / 15) ** 2)  # cheek guards
        n = math.sqrt(x * x + y * y + z * z) or 1.0
        k = 1 + bump / n
        return (x * k, y * k, z * k)

    g = Grid(pt, ni, nj, wrap=True)

    def keep(i, j):
        d = dlon(2 * math.pi * (i + 0.5) / ni)
        la = math.degrees(lat0 + (lat1 - lat0) * (j + 0.5) / nj)
        eyes = -2 < la < 10 and abs(d) < 40            # grid-aligned edges: a clean T, no stair steps
        mouth = la < 0 and abs(d) < 12
        return not (eyes or mouth)
    faces = g.faces(keep)
    top, fan = _pole(g, (0.0, 0.0, 120.0), nj)
    faces += fan
    sp = []
    if seams:
        sp += g.line_i(front + ni // 2, 0, nj) + [(g.v(front + ni // 2, nj), top)]
    return build("showcase", g.verts, faces, sp)


def make(name, seams=False):
    scene_mm()
    return globals()[name](seams)
