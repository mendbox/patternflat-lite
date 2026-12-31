# SPDX-License-Identifier: GPL-3.0-or-later
"""The page as a list of primitives (spec 6) for pdfout. Pure Python, no bpy, no numpy.
Millimetres, origin bottom left, y up. Primitives (tuples):
  ('poly', pts, closed, layer)    ('rect', x, y, w, h, layer, id)
  ('text', x, y, str, size_pt, angle_deg, layer, anchor, bold)   anchor: 'start' | 'middle' | 'end'
  ('group', id) ... ('endgroup',)
A page: dict(size=(w, h), prims=[...], kind='calibration'|'sheet', title=str).

One page: the pieces, with the calibration squares, the ruler and the print instructions in a strip at the bottom."""
import copy
import math

from . import geom2d, layout as LY, offset as OF
from .. import const

MM_PER_PT = 25.4 / 72
STRIP = 58.0              # bottom strip for the squares, the ruler and the print lines


def _rot(p, a):
    c, s = math.cos(a), math.sin(a)
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def _pole(rings):
    """Interior point far from the outline (coarse grid search: a cheap pole of inaccessibility)."""
    outer = rings[0]
    x0, y0, x1, y1 = geom2d.bbox(outer)
    n = 20
    best, bp = -1.0, ((x0 + x1) / 2, (y0 + y1) / 2)
    segs = [(r[i], r[(i + 1) % len(r)]) for r in rings for i in range(len(r))]
    if len(segs) > 600:                     # thin out the test segments of long outlines (distance only)
        step = len(segs) // 600 + 1
        segs = segs[::step]
    for i in range(n):
        for j in range(n):
            p = (x0 + (i + 0.5) * (x1 - x0) / n, y0 + (j + 0.5) * (y1 - y0) / n)
            if not geom2d.point_in_rings(p, rings):
                continue
            d = min(geom2d.dist_point_seg(p, a, b) for a, b in segs)
            if d > best:
                best, bp = d, p
    return bp, max(best, 0.0)


def hole_cap(ring):
    """Largest allowance / hem on a hole ring: HOLE_ALLOW_SHARE of the short side of the hole's minimum-area
    rectangle, whatever the hole's rotation (finding 7 of the 0.1.0 review: the axis box of a turned slot was too
    big and the hem closed the hole)."""
    a = geom2d.min_area_rect_angle(ring)
    x0, y0, x1, y1 = geom2d.bbox([_rot(q, a) for q in ring])
    return const.HOLE_ALLOW_SHARE * min(x1 - x0, y1 - y0)


def _hole_clamp(ring, d):
    cap = hole_cap(ring)
    return [min(x, cap) for x in d]


def pdf_safe(s, fallback):
    """Text the PDF fonts (WinAnsi) can show; else the fallback (finding 17: Cyrillic or CJK names were '????')."""
    import unicodedata
    for ch in s:
        try:
            ch.encode('cp1252')
        except UnicodeEncodeError:
            if not unicodedata.normalize('NFKD', ch).encode('ascii', 'ignore'):
                return fallback
    return s


class Piece:
    """One piece, oriented (up arrow to the top of the sheet, or the long side horizontal when keep_up is off)
    and moved so that its box starts at (0, 0). All geometry is held in the box frame."""

    def __init__(self, ex, p, pair=None):
        self.ex = ex
        self.id = ex['id']
        self.name = pdf_safe(ex.get('name', str(ex['id'])), "Piece %d" % ex['id'])
        self.pair = pair
        self.rotated = False
        keep_up = p.get('keep_up', True)
        self.has_up = ex.get('up') is not None and keep_up
        if self.has_up:
            ang = math.pi / 2 - ex['up']
        else:
            ang = geom2d.min_area_rect_angle(ex['rings'][0]['pts']) if not keep_up else 0.0
        self.up_dir = None
        if ex.get('up') is not None:
            self.up_dir = _rot((math.cos(ex['up']), math.sin(ex['up'])), ang)
        R = lambda q: _rot(q, ang)
        seam_rings = [[R(q) for q in r['pts']] for r in ex['rings']]
        kinds = [list(r['kinds']) for r in ex['rings']]
        for i, r in enumerate(seam_rings):              # outer CCW, holes CW
            a = geom2d.signed_area(r)
            if (i == 0 and a < 0) or (i > 0 and a > 0):
                seam_rings[i] = r[::-1]
                k = kinds[i]
                kinds[i] = [k[(len(k) - 2 - j) % len(k)] for j in range(len(k))]
        allow = p.get('allowance_mm', 0.0)
        hem = p.get('hem_mm', 0.0)
        dist = []
        for i, k in enumerate(kinds):
            d = [hem if x == 'OPEN' else allow for x in k]
            if i > 0:
                d = _hole_clamp(seam_rings[i], d)
            dist.append(d)
        cut, warn = OF.allowance(seam_rings, dist, p.get('allowance_join', 'MITER'), p.get('miter_limit', 2.5))
        if any(x > 0 for d in dist for x in d) and len(cut) < len(seam_rings):
            lost = len(seam_rings) - len(cut)
            warn = ((warn + "; ") if warn else "") + "%d hole%s closed by the allowance / hem" % (
                lost, "" if lost == 1 else "s")
        self.warning = warn
        self.allow = allow
        self.any_allow = any(x > 0 for d in dist for x in d)
        G = {}
        G['seam'] = seam_rings
        G['cut'] = cut
        self.G = G
        self._box()

    def _box(self):
        G = self.G
        pts = [q for r in G['cut'] for q in r]
        x0, y0, x1, y1 = geom2d.bbox(pts)
        self._apply(lambda q: (q[0] - x0, q[1] - y0))
        self.pole, self.clear = _pole(G['cut'])
        head = 9.0                                         # room above the outline for the piece title
        self.ow, self.oh = x1 - x0, y1 - y0
        self.w, self.h = self.ow, self.oh + head
        self.head_y = self.oh + 3.0

    def _apply(self, f):
        G = self.G
        G['seam'] = [[f(q) for q in r] for r in G['seam']]
        G['cut'] = [[f(q) for q in r] for r in G['cut']]

    def rotated90(self):
        """A copy turned by +90 degrees (layout without keep_up)."""
        c = copy.copy(self)
        c.G = copy.deepcopy(self.G)
        c._apply(lambda q: (-q[1], q[0]))
        if self.up_dir is not None:
            c.up_dir = (-self.up_dir[1], self.up_dir[0])
        c.rotated = not self.rotated
        c._box()
        return c

    def xf(self, dx, dy):
        return lambda q: (q[0] + dx, q[1] + dy)

    def prims(self, dx, dy, p):
        T = self.xf(dx, dy)
        G = self.G
        out = []
        for r in G['cut']:
            out.append(('poly', [T(q) for q in r], True, 'cut'))
        if self.any_allow:
            for r in G['seam']:
                out.append(('poly', [T(q) for q in r], True, 'seam'))
        ex = self.ex
        st = ex['status'] if ex['status'] != 'OK' else ''
        out.append(('text', dx + self.w / 2, dy + self.head_y + 1.0,
                    "%d  %s   strain %.2f %%%s" % (self.id, self.name, ex['strain_p95'], ("   " + st) if st else ''),
                    8, 0, 'label', 'middle', True))
        px, py = T(self.pole)
        size = max(6.0, min(16.0, self.clear * 0.6))
        out.append(('text', px, py + size * 0.15, str(self.id), size / MM_PER_PT * 0.75, 0, 'label', 'middle', True))
        y = py - size * 0.45
        for line in self.cut_lines(p):
            out.append(('text', px, y, line, 6.5, 0, 'label', 'middle', False))
            y -= 3.2
        if ex['status'] != 'OK':
            out.append(('text', px, y, ex['status'] + ": add a seam or raise the limit", 6, 0, 'label', 'middle', False))
        if self.up_dir is not None:
            L = min(20.0, 0.2 * min(self.ow, self.oh), max(self.clear - size, 6.0))
            L = max(L, 6.0)
            ux, uy = self.up_dir
            ax, ay = px + size * 0.9 + 2, py
            a0 = (ax - ux * L / 2, ay - uy * L / 2)
            a1 = (ax + ux * L / 2, ay + uy * L / 2)
            nx, ny = -uy, ux
            out.append(('poly', [a0, a1], False, 'up'))
            out.append(('poly', [(a1[0] - ux * 3 + nx * 1.5, a1[1] - uy * 3 + ny * 1.5), a1,
                                 (a1[0] - ux * 3 - nx * 1.5, a1[1] - uy * 3 - ny * 1.5)], False, 'up'))
            ang = math.degrees(math.atan2(uy, ux))
            out.append(('text', ax + nx * 3.5, ay + ny * 3.5, "UP", 6, ang, 'up', 'middle', False))
        return out

    def cut_lines(self, p):
        """'CUT' text at the piece number (spec 5.10)."""
        pr = self.pair
        if not pr or pr['count'] < 2:
            return ["CUT 1"]
        if p.get('pair_mode', 'MARK') == 'ONE':
            if pr['mirrored'] and pr['count'] == 2:
                return ["CUT 2: 1 as shown", "+ 1 mirrored (flip the material)"]
            return ["CUT %d" % pr['count']] + (["(mirrored twins: flip the material", "for every other one)"]
                                               if pr['mirrored'] else [])
        tw, kind = pr['twin']
        return ["CUT 1", ("twin of piece %d, mirrored" % tw) if kind == 'mirrored' else ("same as piece %d" % tw)]


def ruler(x, y):
    """100 mm / 4 in check ruler (spec 5.11), left end at (x, y)."""
    pr = [('group', 'ruler'), ('poly', [(x, y), (x + 101.6, y)], False, 'calib')]
    for t in (0, 50, 100):
        pr.append(('poly', [(x + t, y), (x + t, y - 2.5)], False, 'calib'))
    for t in (0, 50.8, 101.6):
        pr.append(('poly', [(x + t, y), (x + t, y + 2.5)], False, 'calib'))
    pr += [('text', x + 104, y - 2, "100 mm", 6, 0, 'calib', 'start', False),
           ('text', x + 104, y + 1.2, "4 in", 6, 0, 'calib', 'start', False), ('endgroup',)]
    return pr


def squares(x, y):
    return [('rect', x, y, const.CAL_MM, const.CAL_MM, 'calib', 'cal50'),
            ('text', x + 25, y + 25, "50 mm", 9, 0, 'calib', 'middle', True),
            ('rect', x + 58, y, const.CAL_IN_MM, const.CAL_IN_MM, 'calib', 'cal2in'),
            ('text', x + 58 + 25.4, y + 25.4, "2 in", 9, 0, 'calib', 'middle', True)]


PRINT_LINES = ("Print at 100% (Actual size),", "do not fit to page.", "Check: the squares must measure",
               "50 mm and 2 in.")
CAL_MIN_W = 120.0           # squares 108.8 mm, ruler 101.6 mm + its label


def paper_size(p):
    return LY.PAPER[p.get('paper') if p.get('paper') in const.LITE_PAPERS else 'A4']


def calibration_page(p, name="PatternFlat"):
    """One page with the squares, the ruler and the print instructions (operator Calibration page)."""
    W, H = paper_size(p)
    m = p.get('margin_mm', 10.0)
    if W - 2 * m < CAL_MIN_W:
        raise ValueError("Page too narrow for the calibration squares: at least %d mm between the margins."
                         % CAL_MIN_W)
    pr = [('text', m, H - m - 4, "PatternFlat Lite %s - calibration page" % const.VERSION, 12, 0, 'label', 'start', True)]
    pr += squares(m, H - m - 70)
    for i, t in enumerate(PRINT_LINES):
        pr.append(('text', m, H - m - 82 - 5 * i, t, 9, 0, 'label', 'start', i < 2))
    pr += ruler(m, H - m - 110)
    return dict(size=(W, H), prims=pr, kind='calibration', title="%s calibration" % name)


def pages(exports, p, name, pairs=None):
    """-> (pages, warnings): the one page of the pattern. exports: export pieces (core); pairs: marks.pairs() result
    or None. layout.NoRoom when the pieces do not fit on the page."""
    W, H = paper_size(p)
    margin = p.get('margin_mm', 10.0)
    if W - 2 * margin <= 20 or H - 2 * margin - STRIP <= 20:
        raise ValueError("Page too small for the margins.")
    if W - 2 * margin < CAL_MIN_W:
        raise ValueError("Page too narrow for the calibration squares and ruler: at least %d mm between the margins."
                         % CAL_MIN_W)
    name = pdf_safe(name, "pattern")
    pairs = pairs or {}
    pcs = [Piece(ex, p, pairs.get(ex['id'])) for ex in exports]
    warnings = [("piece %d: " % pc.id) + pc.warning for pc in pcs if pc.warning]
    one = p.get('pair_mode', 'MARK') == 'ONE'
    byid = {pc.id: pc for pc in pcs if not (one and pc.pair and pc.pair['group'] != pc.id)}
    gap = p.get('gap_mm', 6.0)
    keep_up = p.get('keep_up', True)
    items = []
    for pc in byid.values():
        it = dict(id=pc.id, w=pc.w, h=pc.h, rot_ok=not keep_up)
        if not keep_up:                      # the real box of the turned piece (title on top): finding 13
            rp = pc.rotated90()
            it['rw'], it['rh'] = rp.w, rp.h
        items.append(it)
    orient = p.get('orientation', 'AUTO')
    tries = {'PORTRAIT': [(W, H)], 'LANDSCAPE': [(H, W)]}.get(orient, [(W, H), (H, W)] if W <= H else [(H, W), (W, H)])
    for i, (SW, SH) in enumerate(tries):
        try:
            placed, w2 = LY.plan(items, SW, SH, margin, gap, STRIP)
            break
        except LY.NoRoom:
            if i == len(tries) - 1:
                raise
    warnings += w2
    pr = []
    for pid, x, y, rot in placed:
        pc = byid[pid]
        if rot:
            pc = pc.rotated90()
        pr += pc.prims(x, y, p)
    pr += squares(margin, margin + 7)
    pr += ruler(margin, margin + 3.5)
    foot = "PatternFlat Lite - %s - Sheet 1 of 1" % name[:40]
    for k, t in enumerate((foot,) + PRINT_LINES):
        pr.append(('text', margin + 115, margin + 50 - 5 * k, t, 7, 0, 'label', 'start', k == 0))
    return [dict(size=(SW, SH), prims=pr, kind='sheet', number=1, title="%s sheet 1" % name)], warnings
