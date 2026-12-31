# SPDX-License-Identifier: GPL-3.0-or-later
"""Structural check of a PDF written by pdfout (spec 9.3.10): xref offsets point at 'N 0 obj', startxref, %%EOF,
page count, streams inflate, q/Q balanced. Also returns the 're' rectangles and MediaBoxes for 9.3.3.
    python3 tests/pdfcheck.py file.pdf"""
import re
import sys
import zlib


def check(path):
    data = open(path, 'rb').read()
    errs = []
    if not data.startswith(b"%PDF-1.4"):
        errs.append("header")
    if not data.rstrip().endswith(b"%%EOF"):
        errs.append("no %%EOF")
    m = re.search(rb"startxref\s+(\d+)", data)
    sx = int(m.group(1)) if m else -1
    if data[sx:sx + 4] != b"xref":
        errs.append("startxref does not point at xref")
    xm = re.search(rb"xref\s+0 (\d+)\s+", data[sx:])
    n = int(xm.group(1))
    pos = sx + xm.end()
    for i in range(1, n):
        off = int(data[pos + 20 * i:pos + 20 * i + 10])
        if not data[off:].startswith(b"%d 0 obj" % i):
            errs.append("xref entry %d wrong" % i)
    pages = len(re.findall(rb"/Type /Page\b", data))
    count = int(re.search(rb"/Count (\d+)", data).group(1))
    if pages != count:
        errs.append("page count %d vs /Count %d" % (pages, count))
    rects, boxes = [], [tuple(float(x) for x in b.split()) for b in re.findall(rb"/MediaBox \[0 0 ([\d. ]+)\]", data)]
    for s in re.finditer(rb"stream\n(.*?)\nendstream", data, re.S):
        try:
            txt = zlib.decompress(s.group(1)).decode('latin-1')
        except zlib.error:
            errs.append("stream does not inflate")
            continue
        q = len(re.findall(r"(?:^|\s)q(?=\s)", txt))
        Q = len(re.findall(r"(?:^|\s)Q(?=\s|$)", txt))
        if q != Q:
            errs.append("q/Q unbalanced %d/%d" % (q, Q))
        rects.append([tuple(float(v) for v in r) for r in re.findall(r"([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+) re S", txt)])
    return dict(errors=errs, pages=pages, rects=rects, boxes=boxes)


if __name__ == "__main__":
    r = check(sys.argv[1])
    print("PDF %s: %d pages, %s" % (sys.argv[1], r['pages'], "OK" if not r['errors'] else r['errors']))
    sys.exit(1 if r['errors'] else 0)
