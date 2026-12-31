# SPDX-License-Identifier: GPL-3.0-or-later
"""MaxRects packing on one page (spec 5.11). Pure Python, no bpy, no numpy. Millimetres, origin at the bottom left
of the page, y up.

Input items: dict(id, w, h) = size of the piece's box (cut line + marks + text) WITHOUT the gap.
Output: list of (id, x, y, rotated); ValueError when the pieces do not fit on the page."""

PAPER = {'A4': (210.0, 297.0), 'LETTER': (215.9, 279.4)}


class NoRoom(ValueError):
    """The pieces do not fit on the page."""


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


def plan(items, page_w, page_h, margin=10.0, gap=6.0, cal_h=8.0):
    """Pack all items on one page. Deterministic. items: dict(id, w, h[, rot_ok, rw, rh]); rot_ok allows a 90
    degree turn (keep_up off) with the box (rw, rh) of the turned piece (default (h, w)). Returns (items, warnings);
    items are (id, x, y, rotated) with (x, y) the bottom-left of the piece box (centred in its cell when the gap had
    to be reduced). NoRoom when one piece or all of them together are larger than the page."""
    x0, y0, x1, y1 = content_area(page_w, page_h, margin, cal_h)
    pw, ph = x1 - x0, y1 - y0
    if pw <= 0 or ph <= 0:
        raise ValueError("Page too small for the margins.")
    warnings = []
    fit = []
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
            raise NoRoom()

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

    page = MaxRects(pw, ph)
    out = []
    for it, w, h, rot in fit:
        f = find(page, it, rot)
        if not f:
            raise NoRoom()
        (sc, fx, fy), w2, h2, r2 = f
        page.place(fx, fy, w2, h2)
        out.append(at(it, fx, fy, w2, h2, r2))
    return out, warnings
