# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal PDF 1.4 writer (spec 6.2) for the pages of draw.py. Standard library only (zlib). Coordinates are
written in points (mm * 72 / 25.4); fonts are the standard Helvetica and Helvetica-Bold, WinAnsiEncoding."""
import unicodedata
import zlib

# line styles (colour, width mm, dash) of the layers, as in the SVG writer of the full version
STYLE = {
    'cut': ('#000000', 0.2117, None),
    'seam': ('#0059e6', 0.1411, '3,1.5'),
    'notch': ('#d91a1a', 0.2117, None),
    'label': ('#333333', 0, None),
    'up': ('#1a8c33', 0.2117, None),
    'dart': ('#bf1abf', 0.1764, '1.5,1'),
    'strain': ('none', 0, None),
    'guide': ('#808080', 0.1058, '2,1'),
    'calib': ('#000000', 0.1764, None),
    'ovfill': ('none', 0, None),
    'ovline': ('#000000', 0.1411, None),
    'ovcrease': ('#808080', 0.0706, None),
}

K = 72.0 / 25.4
# Helvetica widths (AFM, 1/1000 em) for ASCII 32..126
_W = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
      556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
      556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
      556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
      500, 500, 500, 334, 260, 334, 584]
# Helvetica-Bold
_WB = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
       556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722,
       611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556,
       611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778,
       556, 556, 500, 389, 280, 389, 584]


def text_width_mm(s, size_pt, bold=False):
    tab = _WB if bold else _W
    w = 0
    for ch in s:
        o = ord(ch)
        w += tab[o - 32] if 32 <= o <= 126 else (278 if ch == '·' else 556)
    return w / 1000.0 * size_pt / K


def _enc(s):
    out = []
    for ch in s:
        try:
            out.append(ch.encode('cp1252'))
        except UnicodeEncodeError:
            b = unicodedata.normalize('NFKD', ch).encode('ascii', 'ignore') or b'?'
            out.append(b)
    raw = b"".join(out)
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _n(v):
    s = "%.3f" % v
    s = s.rstrip('0').rstrip('.')
    return s if s not in ('-0', '') else '0'


def _rgb(hexcol):
    h = hexcol.lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _stroke(layer):
    col, w_mm, dash = STYLE[layer]
    r, g, b = _rgb(col)
    ops = "%s %s %s RG %s w " % (_n(r), _n(g), _n(b), _n(w_mm * K))
    if dash:
        ops += "[%s] 0 d " % " ".join(_n(float(x) * K) for x in dash.split(','))
    else:
        ops += "[] 0 d "
    return ops


def _content(page):
    import math
    W, H = page['size']
    out = []
    for pr in page['prims']:
        kind = pr[0]
        if kind == 'clip':
            x0, y0, x1, y1 = pr[1]
            out.append("q %s %s %s %s re W n" % (_n(x0 * K), _n(y0 * K), _n((x1 - x0) * K), _n((y1 - y0) * K)))
        elif kind == 'endclip':
            out.append("Q")
        elif kind in ('group', 'endgroup'):
            continue
        elif kind == 'poly':
            _, pts, closed, layer = pr[:4]
            fill = pr[4] if len(pr) > 4 else None
            if len(pts) < 2:
                continue
            path = "%s %s m " % (_n(pts[0][0] * K), _n(pts[0][1] * K))
            path += " ".join("%s %s l" % (_n(x * K), _n(y * K)) for x, y in pts[1:])
            if fill:
                r, g, b = _rgb(fill)
                out.append("%s %s %s rg %s h f" % (_n(r), _n(g), _n(b), path))
                continue
            out.append(_stroke(layer) + path + (" h S" if closed else " S"))
        elif kind == 'rect':
            _, x, y, w, h, layer, _id = pr
            out.append(_stroke(layer) + "%s %s %s %s re S" % (_n(x * K), _n(y * K), _n(w * K), _n(h * K)))
        elif kind == 'circle':
            _, x, y, r, layer = pr
            c = 0.5523 * r
            pts = [(x + r, y), (x + r, y + c, x + c, y + r, x, y + r), (x - c, y + r, x - r, y + c, x - r, y),
                   (x - r, y - c, x - c, y - r, x, y - r), (x + c, y - r, x + r, y - c, x + r, y)]
            path = "%s %s m " % (_n(pts[0][0] * K), _n(pts[0][1] * K))
            for q in pts[1:]:
                path += " ".join(_n(v * K) for v in q) + " c "
            out.append(_stroke(layer) + path + "S")
        elif kind == 'text':
            _, x, y, s, size, ang, layer, anchor, bold = pr
            col = STYLE[layer][0] if layer != 'calib' else '#000000'
            r, g, b = _rgb(col)
            w = text_width_mm(s, size, bold)
            shift = {'start': 0.0, 'middle': -w / 2, 'end': -w}[anchor]
            a = math.radians(ang)
            ca, sa = math.cos(a), math.sin(a)
            # baseline a third of the size below the anchor point (SVG uses dominant-baseline middle)
            dy = -size / K * 0.35
            tx = x + shift * ca - dy * sa
            ty = y + shift * sa + dy * ca
            out.append("BT %s %s %s rg /%s %s Tf %s %s %s %s %s %s Tm (%s) Tj ET" % (
                _n(r), _n(g), _n(b), 'F2' if bold else 'F1', _n(size), _n(ca), _n(sa), _n(-sa), _n(ca),
                _n(tx * K), _n(ty * K), _enc(s).decode('latin-1')))
    return "\n".join(out).encode('latin-1')


def write(path, pages, title="pattern", producer="PatternFlat"):
    objs = []                                   # bytes of objects 1..n

    def add(b):
        objs.append(b)
        return len(objs)

    cat = add(b"")
    pages_id = add(b"")
    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    info = add(("<< /Producer (%s) /Title (%s) >>" % (_enc(producer).decode('latin-1'), _enc(title).decode('latin-1'))).encode('latin-1'))
    kids = []
    for pg in pages:
        W, H = pg['size']
        data = zlib.compress(_content(pg))
        cid = add(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream")
        pid = add(("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.3f %.3f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> "
                   "/Contents %d 0 R >>" % (pages_id, W * K, H * K, f1, f2, cid)).encode('latin-1'))
        kids.append(pid)
    objs[cat - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
    objs[pages_id - 1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode('latin-1')
    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = []
    for i, b in enumerate(objs, 1):
        offs.append(len(buf))
        buf += b"%d 0 obj\n" % i + b + b"\nendobj\n"
    x = len(buf)
    buf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        buf += b"%010d 00000 n \n" % o
    buf += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, cat, info, x)
    with open(path, 'wb') as fh:
        fh.write(bytes(buf))
    return path
