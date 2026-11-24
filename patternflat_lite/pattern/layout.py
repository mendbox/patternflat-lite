# SPDX-License-Identifier: GPL-3.0-or-later
"""Pages, MaxRects packing and tiles (spec 5.11). Pure Python, no bpy, no numpy. Millimetres, origin at the
bottom left of the page, y up.

Input items: dict(id, w, h) = size of the piece's box (cut line + marks + text) WITHOUT the gap.
Output: list of page dicts: kind 'sheet' with items [(id, x, y)] (bottom-left of the box), or kind 'tile' with
dict(id, r, c, rows, cols, rect=(x0, y0, x1, y1) in the box frame)."""
import math

PAPER = {'A4': (210.0, 297.0), 'LETTER': (215.9, 279.4)}


def content_area(w, h, margin, cal_h):
    """(x0, y0, x1, y1) of the area pieces may use; the calibration strip is at the bottom."""
    return (margin, margin + cal_h, w - margin, h - margin)


class MaxRects:
    """Maximal rectangles bin, best short side fit (BSSF)."""

    def __init__(self, w, h):
        self.free = [(0.0, 0.0, w, h)]

    def find(self, w, h):
        best = None
        for fx, fy, fw, fh in self.free:
            if w <= fw + 1e-9 and h <= fh + 1e-9:
                score = (min(fw - w, fh - h), max(fw - w, fh - h))
                if best is None or score < best[0]:
                    best = (score, fx, fy)
        return best

    def place(self, x, y, w, h):
        out = []
        for fx, fy, fw, fh in self.free:
            if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                out.append((fx, fy, fw, fh))
                continue
            if x > fx:
                out.append((fx, fy, x - fx, fh))
            if x + w < fx + fw:
                out.append((x + w, fy, fx + fw - x - w, fh))
            if y > fy:
                out.append((fx, fy, fw, y - fy))
            if y + h < fy + fh:
                out.append((fx, y + h, fw, fy + fh - y - h))
        # drop rectangles inside others
        keep = []
        for i, a in enumerate(out):
            if a[2] <= 1e-9 or a[3] <= 1e-9:
                continue
            inside = False
            for j, b in enumerate(out):
                if i != j and a[0] >= b[0] - 1e-9 and a[1] >= b[1] - 1e-9 and a[0] + a[2] <= b[0] + b[2] + 1e-9 \
                        and a[1] + a[3] <= b[1] + b[3] + 1e-9 and (a != b or i > j):
                    inside = True
                    break
            if not inside:
                keep.append(a)
        self.free = keep


def tiles_for(w, h, pw, ph, overlap):
    px, py = pw - overlap, ph - overlap
    cols = max(1, math.ceil((w - overlap) / px))
    rows = max(1, math.ceil((h - overlap) / py))
    return rows, cols, px, py


TILE_CAPTION = 7.0          # strip at the top of the content area of a tile page: caption and mini map


def plan(items, page_w, page_h, margin=10.0, gap=6.0, overlap=10.0, cal_h=8.0):
    """Pack items on pages; items larger than the content area are tiled. Deterministic.
    items: dict(id, w, h[, rot_ok, rw, rh]); rot_ok allows a 90 degree turn (keep_up off) with the box (rw, rh)
    of the turned piece (default (h, w)). Returns (pages, warnings); sheet items are (id, x, y, rotated) with
    (x, y) the bottom-left of the piece box (centred in its cell when the gap had to be reduced)."""
    x0, y0, x1, y1 = content_area(page_w, page_h, margin, cal_h)
    pw, ph = x1 - x0, y1 - y0
    if pw <= 0 or ph <= 0 or ph - TILE_CAPTION <= overlap:
        raise ValueError("Page too small for the margins.")
    warnings = []
    fit, big = [], []
    dims = {}
    for it in items:
        dims[(it['id'], False)] = (it['w'], it['h'])
        dims[(it['id'], True)] = (it.get('rw', it['h']), it.get('rh', it['w']))
    for it in sorted(items, key=lambda i: (-(i['w'] + gap) * (i['h'] + gap), i['id'])):
        sizes = [(it['w'], it['h'], False)] + ([dims[(it['id'], True)] + (True,)] if it.get('rot_ok') else [])
        done = False
        for w0, h0, rot in sizes:
            w, h = w0 + gap, h0 + gap
            if w <= pw + 1e-9 and h <= ph + 1e-9:
                fit.append((it, w, h, rot))
                done = True
                break
        if done:
            continue
        for w0, h0, rot in sizes:
            if w0 <= pw + 1e-9 and h0 <= ph + 1e-9:
                warnings.append("piece %d: the gap around it was reduced to fit the sheet" % it['id'])
                fit.append((it, min(w0 + gap, pw), min(h0 + gap, ph), rot))
                done = True
                break
        if not done:
            big.append(it)
    bins, pages = [], []

    def cell(it, rot):
        w0, h0 = dims[(it['id'], rot)]
        return min(w0 + gap, max(pw, w0)), min(h0 + gap, max(ph, h0))

    def find(b, it, rot):
        cand = []
        for r in ([rot, not rot] if it.get('rot_ok') else [rot]):
            w, h = cell(it, r)
            f = b.find(w, h)
            if f:
                cand.append((f, w, h, r))
        return min(cand, key=lambda c: c[0][0]) if cand else None

    def at(it, fx, fy, w2, h2, r2):
        w0, h0 = dims[(it['id'], r2)]
        return (it['id'], x0 + fx + (w2 - w0) / 2, y0 + fy + (h2 - h0) / 2, r2)

    for it, w, h, rot in fit:
        for b, pg in zip(bins, pages):
            f = find(b, it, rot)
            if f:
                (sc, fx, fy), w2, h2, r2 = f
                b.place(fx, fy, w2, h2)
                pg['items'].append(at(it, fx, fy, w2, h2, r2))
                break
        else:
            b = MaxRects(pw, ph)
            (sc, fx, fy), w2, h2, r2 = find(b, it, rot)
            b.place(fx, fy, w2, h2)
            bins.append(b)
            pages.append(dict(kind='sheet', items=[at(it, fx, fy, w2, h2, r2)]))
    tph = ph - TILE_CAPTION
    for it in sorted(big, key=lambda i: i['id']):
        rows, cols, px, py = tiles_for(it['w'], it['h'], pw, tph, overlap)
        for r in reversed(range(rows)):                 # top row first
            for c in range(cols):
                pages.append(dict(kind='tile', id=it['id'], r=r, c=c, rows=rows, cols=cols,
                                  rect=(c * px, r * py, c * px + pw, r * py + tph), origin=(x0, y0),
                                  step=(px, py), overlap=overlap, caption_y=y0 + tph))
    return pages, warnings


def shelf(items, width, gap=6.0):
    """SINGLE_SHEET (spec 5.11): shelf packing, pieces by decreasing height, rows left to right.
    -> ([(id, x, y)] bottom-left of each box from the sheet's content origin, total length)."""
    out = []
    x = y = row = 0.0
    for it in sorted(items, key=lambda i: (-i['h'], i['id'])):
        w, h = it['w'], it['h']
        if x > 0 and x + w > width + 1e-9:
            y += row + gap
            x, row = 0.0, 0.0
        out.append((it['id'], x, y))
        x += w + gap
        row = max(row, h)
    return out, (y + row if out else 0.0)


def tile_crosses(t):
    """Registration crosses of a tile in the box frame (spec 5.11): corners of the overlap strips, only where
    the neighbour tile exists."""
    px, py = t['step']
    ov = t['overlap']
    r, c, rows, cols = t['r'], t['c'], t['rows'], t['cols']
    pw, ph = px + ov, py + ov
    xs, ys = [], []
    if c > 0:
        xs += [c * px, c * px + ov]
    if c < cols - 1:
        xs += [c * px + pw - ov, c * px + pw]
    if r > 0:
        ys += [r * py, r * py + ov]
    if r < rows - 1:
        ys += [r * py + ph - ov, r * py + ph]
    out = []
    allx = sorted(set([c * px, c * px + pw] + xs))
    ally = sorted(set([r * py, r * py + ph] + ys))
    for x in allx:
        for y in ally:
            if x in xs or y in ys:
                out.append((x, y))
    return out
