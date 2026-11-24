# SPDX-License-Identifier: GPL-3.0-or-later
"""Pages as lists of primitives (spec 6) for pdfout. Pure Python, no bpy, no numpy.
Millimetres, origin bottom left, y up. Primitives (tuples):
  ('poly', pts, closed, layer[, fill])    ('rect', x, y, w, h, layer, id)
  ('text', x, y, str, size_pt, angle_deg, layer, anchor, bold)   anchor: 'start' | 'middle' | 'end'
  ('circle', x, y, r, layer)              ('clip', (x0, y0, x1, y1))   ('endclip',)
  ('group', id) ... ('endgroup',)
A page: dict(size=(w, h), prims=[...], kind='overview'|'calibration'|'sheet'|'tile'|'plotter', title=str).

Page order (spec 5.11): overview (page 1, and "overview, continued" pages when the index does not fit), or a
calibration page when the overview is off and calibration = FIRST_ONLY; then the sheets of the layout; then the
tiles of the big pieces (by piece number, rows top to bottom, columns left to right). SINGLE_SHEET: the overview
pages on `paper`, then one plotter sheet."""
import copy
import math

from . import geom2d, layout as LY, offset as OF
from .. import const

heat = OV = None          # PatternFlat Lite: strain colours and overview page are in the full version only

MM_PER_PT = 25.4 / 72
STRIP_EVERY = 58.0
STRIP = 8.0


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


def _nearest_ring(rings, pt):
    best, bi = float('inf'), 0
    for i, r in enumerate(rings):
        for k in range(len(r)):
            d = geom2d.dist_point_seg(pt, r[k], r[(k + 1) % len(r)])
            if d < best:
                best, bi = d, i
    return bi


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
        ring_allow = []
        for i, k in enumerate(kinds):
            d = [hem if x == 'OPEN' else allow for x in k]
            if i > 0:
                d = _hole_clamp(seam_rings[i], d)
                ring_allow.append(min(allow, hole_cap(seam_rings[i])))
            else:
                ring_allow.append(allow)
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
        G['darts'] = [[R(q) for q in d] for d in ex['dart_lines']]
        G['tips'] = [R(q) for q in ex['dart_tips']]
        nl = p.get('notch_len_mm', 4.0)
        G['notches'] = []
        if p.get('notches', True):
            for pt, n in ex['notches']:
                pt, n = R(pt), R(n)
                al = ring_allow[_nearest_ring(seam_rings, pt)] if len(seam_rings) > 1 else allow
                if al > 0:
                    a = (pt[0] - n[0] * al, pt[1] - n[1] * al)
                    L = min(nl, 0.8 * al)
                else:
                    a, L = pt, nl
                G['notches'].append((a, (a[0] + n[0] * L, a[1] + n[1] * L)))
        G['labels'] = []
        if p.get('labels', True):
            for t, q, a, _ in ex['texts']:
                a = (a + math.degrees(ang) if a else 0.0) % 360
                if 90 < a < 270:
                    a -= 180
                G['labels'].append((t, R(q), a))
        G['tris'] = [[R(q) for q in t] for t in ex.get('tris', [])] if p.get('fill_strain') else []
        self.tri_col = []
        if G['tris']:
            lim = p.get('max_strain_pct', 3.0)
            self.tri_col = [heat.hexcolor(e, s, lim) for e, s in zip(ex['tri_e'], ex['tri_sgn'])]
        self.G = G
        self._box()

    def _box(self):
        G = self.G
        pts = [q for r in G['cut'] for q in r] + [q for n_ in G['notches'] for q in n_]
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
        G['darts'] = [[f(q) for q in d] for d in G['darts']]
        G['tips'] = [f(q) for q in G['tips']]
        G['notches'] = [(f(a), f(b)) for a, b in G['notches']]
        G['labels'] = [(t, f(q), a) for t, q, a in G['labels']]
        G['tris'] = [[f(q) for q in t] for t in G['tris']]

    def rotated90(self):
        """A copy turned by +90 degrees (layout without keep_up)."""
        c = copy.copy(self)
        c.G = copy.deepcopy(self.G)
        c._apply(lambda q: (-q[1], q[0]))
        c.G['labels'] = [(t, q, (a + 90) % 360 - (180 if 90 < (a + 90) % 360 < 270 else 0)) for t, q, a in c.G['labels']]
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
        for t, col in zip(G['tris'], self.tri_col):
            out.append(('poly', [T(q) for q in t], True, 'strain', col))
        for r in G['cut']:
            out.append(('poly', [T(q) for q in r], True, 'cut'))
        if self.any_allow:
            for r in G['seam']:
                out.append(('poly', [T(q) for q in r], True, 'seam'))
        for d in G['darts']:
            out.append(('poly', [T(q) for q in d], False, 'dart'))
        for q in G['tips']:
            out.append(('circle', T(q)[0], T(q)[1], 1.0, 'dart'))
        for a, b in G['notches']:
            out.append(('poly', [T(a), T(b)], False, 'notch'))
        lp = p.get('label_pt', 8.0)
        for t, q, a in G['labels']:
            out.append(('text', T(q)[0], T(q)[1], t, lp, a, 'label', 'middle', False))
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


def print_lines(p):
    """The two 'check the squares' lines only when squares are printed (finding 16)."""
    return PRINT_LINES if p.get('calibration', 'FIRST_ONLY') != 'OFF' else PRINT_LINES[:2]


def paper_size(p):
    return LY.PAPER[p.get('paper') if p.get('paper') in const.LITE_PAPERS else 'A4']      # PatternFlat Lite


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


def _index_rows(pcs, seams, sheet_of, p, line_mode):
    rows = [("Pieces (number, name, size, how many to cut, sheets)", True)]
    for pc in pcs:
        pr = pc.pair
        if pr and pr['count'] > 1:
            tw, kind = pr['twin']
            if p.get('pair_mode', 'MARK') == 'ONE':
                cut = ("not drawn: %s of piece %d" % ("mirror" if kind == 'mirrored' else "copy", pr['group'])
                       if pr['group'] != pc.id else "CUT %d" % pr['count'])
            else:
                cut = "CUT 1, %s %d" % ("mirror twin of" if kind == 'mirrored' else "same as", tw)
        else:
            cut = "CUT 1"
        sh = sheet_of.get(pc.id, [])
        rows.append(("%3d  %-22s %5.0f x %4.0f mm  strain %5.2f %%  darts %d  %-7s %s  sheets %s" % (
            pc.id, pc.name[:22], pc.ow, pc.oh, pc.ex['strain_p95'], pc.ex['darts'], pc.ex['status'], cut,
            ", ".join(str(x) for x in sh) or "-"), False))
    real = [s for s in seams if s['pieces']]
    rows += [("", False), ("Seams (both sides carry the same label; length on the model, sides on the pattern, "
                           "notches)", True)]
    for s in real:
        if s.get('one_side'):
            rows.append(("%-4s pieces %-8s model %6.1f mm  side %6.1f mm (the other piece could not be flattened)" % (
                s['label'], "-".join(str(x) for x in s['pieces']), s['L3'], max(s['LA'], s['LB'])), False))
            continue
        rows.append(("%-4s pieces %-8s model %6.1f mm  sides %6.1f / %6.1f mm  notches %d%s%s" % (
            s['label'], "-".join(str(x) for x in s['pieces']), s['L3'], s['LA'], s['LB'], s.get('n_notches', 0),
            "  dart" if s['dart'] else "", "  sides differ: ease in between notches" if s.get('ease') else ""), False))
    return rows


def _overview_pages(pcs, seams, p, name, info_lines, model, sheet_of, W, H):
    m = p.get('margin_mm', 10.0)
    cal = p.get('calibration', 'FIRST_ONLY')
    strip = STRIP_EVERY if cal == 'EVERY_PAGE' else STRIP
    pr = [('text', m, H - m - 4, "PatternFlat %s  -  %s  -  assembly overview" % (const.VERSION, name), 12, 0,
           'label', 'start', True)]
    if cal == 'FIRST_ONLY':
        pr += squares(m, H - m - 62)
        tx, ty = m + 115, H - m - 20
    else:
        tx, ty = m, H - m - 12
    for i, t in enumerate(print_lines(p)):
        pr.append(('text', tx, ty - 5 * i, t, 8, 0, 'label', 'start', i < 2))
    y = (H - m - 70) if cal == 'FIRST_ONLY' else (H - m - 36)
    for line in info_lines:
        pr.append(('text', m, y, line, 7, 0, 'label', 'start', False))
        y -= 4.0
    line_mode = False
    if model is not None and p.get('overview', True):
        vh = min(115.0, (y - (m + strip)) * 0.6)
        vp, line_mode = OV.views(model, p.get('overview_views', {'FRONT', 'RIGHT'}), m, y - vh, W - m, y - 2,
                                 const.OVERVIEW_FILL_MAX_TRIS)
        pr += vp
        y -= vh + 2
        pr.append(('text', m, y, "Not to scale: overview only." + (
            "  Line view: hidden lines not removed." if line_mode else ""), 6.5, 0, 'label', 'start', False))
        y -= 6
    rows = _index_rows(pcs, seams, sheet_of, p, line_mode)
    out = []
    page_pr = pr
    for text, bold in rows:
        if y < m + strip + 6:
            out.append(dict(size=(W, H), prims=page_pr, kind='overview'))
            page_pr = [('text', m, H - m - 4, "%s - overview, continued" % name, 10, 0, 'label', 'start', True)]
            y = H - m - 14
        page_pr.append(('text', m, y, text, 7, 0, 'label', 'start', bold))
        y -= 3.6
    out.append(dict(size=(W, H), prims=page_pr, kind='overview'))
    return out


def _plan_pages(pcs, p, W, H, strip):
    """PAGES mode: (plan, SW, SH, warnings, variants) with variants: id -> rotated Piece when used."""
    margin = p.get('margin_mm', 10.0)
    gap = p.get('gap_mm', 6.0)
    ov = p.get('tile_overlap_mm', 10.0)
    keep_up = p.get('keep_up', True)
    items = []
    for pc in pcs:
        it = dict(id=pc.id, w=pc.w, h=pc.h, rot_ok=not keep_up)
        if not keep_up:                      # the real box of the turned piece (title on top): finding 13
            rp = pc.rotated90()
            it['rw'], it['rh'] = rp.w, rp.h
        items.append(it)
    orient = p.get('orientation', 'AUTO')
    tries = {'PORTRAIT': [(W, H)], 'LANDSCAPE': [(H, W)]}.get(orient, [(W, H), (H, W)] if W <= H else [(H, W), (W, H)])
    best = None
    for w_, h_ in tries:
        pl, w2 = LY.plan(items, w_, h_, margin, gap, ov, strip)
        if best is None or len(pl) < len(best[0]):
            best = (pl, w2, w_, h_)
    return best


def pages(exports, seams, p, name, info_lines=(), model=None, pairs=None):
    """-> (pages, warnings). exports: export pieces (core); seams: seam dicts (label, pieces, L3, LA, LB, dart);
    model: overview model (overview.py) or None; pairs: marks.pairs() result or None."""
    p = dict(p, **const.LITE_FORCED)          # PatternFlat Lite gate, also for a caller that goes around core
    model = None
    W, H = paper_size(p)
    margin = p.get('margin_mm', 10.0)
    cal = p.get('calibration', 'FIRST_ONLY')
    strip = STRIP_EVERY if cal == 'EVERY_PAGE' else STRIP
    if W - 2 * margin <= 20 or H - 2 * margin - strip <= 20:
        raise ValueError("Page too small for the margins.")
    if cal != 'OFF' and W - 2 * margin < CAL_MIN_W:
        raise ValueError("Page too narrow for the calibration squares and ruler: at least %d mm between the margins "
                         "(or Calibration Off)." % CAL_MIN_W)
    name = pdf_safe(name, "pattern")
    pairs = pairs or {}
    pcs_all = [Piece(ex, p, pairs.get(ex['id'])) for ex in exports]
    warnings = [("piece %d: " % pc.id) + pc.warning for pc in pcs_all if pc.warning]
    if p.get('fill_strain') and sum(len(pc.G['tris']) for pc in pcs_all) > const.FILL_MAX_TRIS:
        warnings.append("strain fill skipped (too many triangles)")
        for pc in pcs_all:
            pc.G['tris'], pc.tri_col = [], []
    one = p.get('pair_mode', 'MARK') == 'ONE'
    drawn = [pc for pc in pcs_all if not (one and pc.pair and pc.pair['group'] != pc.id)]
    byid = {pc.id: pc for pc in drawn}
    body = []                                   # pages after the overview
    sheet_rel = {}                              # piece id -> [index in body]
    if p.get('layout_mode', 'PAGES') == 'SINGLE_SHEET':
        SW = p.get('sheet_width_mm', 914.0)
        cw = SW - 2 * margin
        items = []
        for pc in drawn:
            if pc.w > cw:
                if not p.get('keep_up', True) and pc.h <= cw:
                    pc = pc.rotated90()
                    byid[pc.id] = pc
                else:
                    raise ValueError("Piece %d is wider than the sheet" % pc.id)
            items.append(dict(id=pc.id, w=pc.w, h=pc.h))
        pos, length = LY.shelf(items, cw, p.get('gap_mm', 6.0))
        SH = length + 2 * margin + strip
        if SH > const.MAX_SHEET_MM:
            raise ValueError("Sheet longer than 5000 mm (PDF limit).")
        pr = []
        for pid, x, y in pos:
            pr += byid[pid].prims(margin + x, margin + strip + y, p)
            sheet_rel.setdefault(pid, []).append(0)
        body.append(dict(size=(SW, SH), prims=pr, kind='plotter'))
    else:
        plan, w2, SW, SH = _plan_pages(drawn, p, W, H, strip)
        warnings += w2
        for pg in plan:
            pr = []
            if pg['kind'] == 'sheet':
                for it in pg['items']:
                    pid, x, yy = it[:3]
                    pc = byid[pid]
                    if len(it) > 3 and it[3]:
                        pc = pc.rotated90()
                    pr += pc.prims(x, yy, p)
                    sheet_rel.setdefault(pid, []).append(len(body))
                body.append(dict(size=(SW, SH), prims=pr, kind='sheet', items=pg['items']))
            else:
                pc = byid[pg['id']]
                x0, y0 = pg['origin']
                rx0, ry0, rx1, ry1 = pg['rect']
                dx, dy = x0 - rx0, y0 - ry0
                pr.append(('clip', (x0, y0, x0 + rx1 - rx0, y0 + ry1 - ry0)))
                pr += pc.prims(dx, dy, p)
                pr.append(('endclip',))
                pr.append(('poly', [(x0, y0), (x0 + rx1 - rx0, y0), (x0 + rx1 - rx0, y0 + ry1 - ry0),
                                    (x0, y0 + ry1 - ry0)], True, 'guide'))
                for cx, cy in LY.tile_crosses(pg):
                    X, Y = cx + dx, cy + dy
                    pr.append(('poly', [(X - 3, Y), (X + 3, Y)], False, 'guide'))
                    pr.append(('poly', [(X, Y - 3), (X, Y + 3)], False, 'guide'))
                sheet_rel.setdefault(pc.id, []).append(len(body))
                body.append(dict(size=(SW, SH), prims=pr, kind='tile', tile=pg))
    # front pages
    want_over = p.get('overview', True)
    front = []
    if want_over or cal == 'FIRST_ONLY':
        dummy = {k: [0] * len(v) for k, v in sheet_rel.items()}
        if want_over:
            n_front = len(_overview_pages(drawn, seams, p, name, info_lines, model, dummy, W, H))
        else:
            n_front = 1
        sheet_of = {k: sorted(set(n_front + 1 + i for i in v)) for k, v in sheet_rel.items()}
        if want_over:
            front = _overview_pages(drawn, seams, p, name, info_lines, model, sheet_of, W, H)
        else:
            front = [calibration_page(p, name)]
    out = front + body
    N = len(out)
    sheet_no = {}
    for i, pg in enumerate(out, 1):
        pg['number'] = i
        if pg['kind'] == 'tile':
            t = pg['tile']
            sheet_no[(t['id'], t['r'], t['c'])] = i
    for i, pg in enumerate(out, 1):
        Wp, Hp = pg['size']
        if pg['kind'] == 'tile':
            t = pg['tile']
            nb = [sheet_no.get((t['id'], t['r'] + a, t['c'] + b)) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            nb = sorted(x for x in nb if x)
            x0 = t['origin'][0]
            cy = t.get('caption_y', Hp - margin - LY.TILE_CAPTION) + LY.TILE_CAPTION / 2
            pg['prims'].append(('text', x0 + 2, cy, "Piece %d, tile %d/%d (row %d, col %d), join with sheets %s" % (
                t['id'], (t['rows'] - 1 - t['r']) * t['cols'] + t['c'] + 1, t['rows'] * t['cols'], t['rows'] - t['r'],
                t['c'] + 1, ", ".join(map(str, nb)) or "-"), 7, 0, 'label', 'start', True))
            s = min(3.0, (LY.TILE_CAPTION - 1.0) / max(t['rows'], 1), 40.0 / max(t['cols'], 1))
            mx = Wp - margin - t['cols'] * s
            for r in range(t['rows']):
                for c in range(t['cols']):
                    rx, ry = mx + c * s, cy - t['rows'] * s / 2 + r * s
                    pg['prims'].append(('poly', [(rx, ry), (rx + s, ry), (rx + s, ry + s), (rx, ry + s)], True,
                                        'guide' if (r, c) != (t['r'], t['c']) else 'notch'))
        foot = "PatternFlat Lite - %s - Sheet %d of %d" % (name[:40], i, N)
        if cal == 'EVERY_PAGE':
            pg['prims'] += squares(margin, margin + 7)
            pg['prims'] += ruler(margin, margin + 3.5)
            tx = margin + 115
            for k, t in enumerate((foot,) + print_lines(p)):
                pg['prims'].append(('text', tx, margin + 50 - 5 * k, t, 7, 0, 'label', 'start', k == 0))
        else:
            if cal != 'OFF':
                pg['prims'] += ruler(margin, margin + 3.5)
            pg['prims'].append(('text', Wp - margin, margin + 1.5, foot + " - Print at 100%, do not fit to page",
                                6, 0, 'label', 'end', False))
        pg['title'] = "%s sheet %d" % (name, i)
    return out, warnings


def preview_geometry(exports, p, pairs=None, sheet_gap=20.0):
    """Triangles and sheet outlines for the layout preview object: pieces at their place on the sheets of the
    PAGES layout (sheet i at x = i * (W + gap)); big pieces whole, in a row after the sheets.
    -> (tris [(p, p, p)], tri strain, tri sign, lines [(a, b)])."""
    W, H = paper_size(p)
    margin = p.get('margin_mm', 10.0)
    strip = STRIP_EVERY if p.get('calibration') == 'EVERY_PAGE' else STRIP
    q = dict(p, fill_strain=True, notches=False, labels=False, allowance_mm=0.0, hem_mm=0.0)
    pcs = [Piece(ex, q, (pairs or {}).get(ex['id'])) for ex in exports]
    exm = {ex['id']: ex for ex in exports}
    plan, _, SW, SH = _plan_pages(pcs, q, W, H, strip)
    byid = {pc.id: pc for pc in pcs}
    tris, es, ss, lines = [], [], [], []
    x = 0.0
    for pg in plan:
        if pg['kind'] != 'sheet':
            continue
        lines += [((x, 0), (x + SW, 0)), ((x + SW, 0), (x + SW, SH)), ((x + SW, SH), (x, SH)), ((x, SH), (x, 0))]
        for it in pg['items']:
            pid, px, py = it[:3]
            pc = byid[pid].rotated90() if len(it) > 3 and it[3] else byid[pid]
            ex = exm[pid]
            for t, e, s in zip(pc.G['tris'], ex.get('tri_e', []), ex.get('tri_sgn', [])):
                tris.append([(x + px + a, py + b) for a, b in t])
                es.append(e)
                ss.append(s)
        x += SW + sheet_gap
    for pg in plan:
        if pg['kind'] == 'tile' and pg['r'] == pg['rows'] - 1 and pg['c'] == 0:
            pc = byid[pg['id']]
            ex = exm[pg['id']]
            for t, e, s in zip(pc.G['tris'], ex.get('tri_e', []), ex.get('tri_sgn', [])):
                tris.append([(x + a, b) for a, b in t])
                es.append(e)
                ss.append(s)
            x += pc.w + sheet_gap
    return tris, es, ss, lines
