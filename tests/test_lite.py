# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless test of PatternFlat Lite (free features, the paid gates, coexistence with the full PatternFlat).

  blender -b --factory-startup --python tests/test_lite.py -- <out_dir>

Runs the add-on from the source folder next to tests/. PF_PRO=<folder that holds the `patternflat` package> also
enables the full version at the same time (default: ../../patternflat when it exists; the coexistence checks are
skipped without it). Prints one CHECK line per check and a final ADDON line.
"""
import json
import os
import re
import shutil
import sys
import traceback

import bpy
import bmesh

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import fixtures  # noqa: E402
import pdfcheck  # noqa: E402
import patternflat_lite as pl  # noqa: E402
from patternflat_lite import const, core  # noqa: E402

OUT = os.path.abspath(sys.argv[sys.argv.index("--") + 1])
shutil.rmtree(OUT, ignore_errors=True)       # files of an earlier run must not pass the checks
os.makedirs(OUT, exist_ok=True)
VER = "%d.%d.%d" % bpy.app.version
PRO_DIR = os.environ.get("PF_PRO") or os.path.normpath(os.path.join(ROOT, "..", "patternflat"))
results = []


def check(name, ok, note=""):
    results.append(bool(ok))
    print("CHECK %02d %-52s %s %s" % (len(results), name, "OK" if ok else "FAIL", note), flush=True)


def S():
    return bpy.context.scene.patternflat_lite_settings


def result():
    return json.loads(bpy.context.scene.patternflat_lite_result or "{}")


def op(name, **kw):
    try:
        return getattr(bpy.ops.patternflat_lite, name)(**kw), ""
    except RuntimeError as ex:
        return {'ERROR'}, str(ex)


def reset():
    try:
        pl.unregister()
    except Exception:
        pass
    bpy.ops.wm.read_factory_settings(use_empty=True)
    pl.register()


def select(ob):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def plane(name, w, h, n=6):
    bm = bmesh.new()
    for j in range(n + 1):
        for i in range(n + 1):
            bm.verts.new((w * i / n, h * j / n, 0.0))
    bm.verts.ensure_lookup_table()
    for j in range(n):
        for i in range(n):
            v = lambda a, b: bm.verts[b * (n + 1) + a]
            bm.faces.new((v(i, j), v(i + 1, j), v(i + 1, j + 1), v(i, j + 1)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


class _Layout:
    """Stand-in for a panel layout: records what draw() asks for and checks every prop() name exists."""
    def __init__(self, log):
        self.log = log

    def __getattr__(self, name):
        if name in ("column", "row", "box", "grid_flow", "split"):
            return lambda *a, **k: _Layout(self.log)
        if name in ("label", "separator"):
            return lambda *a, **k: self.log.append((name, k.get("text", "")))
        raise AttributeError(name)

    def prop(self, data, name, **k):
        if name not in data.bl_rna.properties:
            raise KeyError("no property %s" % name)
        self.log.append(("prop", name))

    def operator(self, idname, **k):
        mod, fn = idname.split(".")
        if idname != "wm.url_open" and fn not in dir(getattr(bpy.ops, mod)):
            raise KeyError("no operator %s" % idname)
        self.log.append(("operator", idname))
        return type("OpProps", (), {})()


class _Ctx:
    def __init__(self):
        self.region = type("R", (), {"width": 300})()

    def __getattr__(self, name):
        return getattr(bpy.context, name)


def draw_panels():
    """Every panel draw() with a stand-in layout. -> (log, error or "")."""
    log = []
    try:
        for cls in pl.ui.classes:
            cls.draw(type("Self", (), {"layout": _Layout(log)})(), _Ctx())   # draw() only reads self.layout
    except Exception as ex:
        traceback.print_exc()
        return log, repr(ex)
    return log, ""


def files(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def main():
    reset()
    # ---- registration: what Lite has, what it must not have
    have = {n for n in dir(bpy.ops.patternflat_lite)}
    check("operators of Lite registered",
          {"check", "suggest_seams", "generate", "export", "calibration_page", "open_folder", "simplify_copy"} <= have,
          sorted(have))
    check("no strain view / clear preview operator", not ({"strain_view", "clear_preview"} & have))
    props = set(S().bl_rna.properties.keys())
    paid = {"auto_darts", "max_darts", "notches", "notch_spacing_mm", "labels", "layout_mode", "sheet_width_mm",
            "tile_overlap_mm", "calibration", "build_preview", "export_svg", "overview", "overview_views", "fill_strain",
            "custom_w_mm"}
    check("no paid settings", not (paid & props), sorted(paid & props))
    presets = [i.identifier for i in S().bl_rna.properties["preset"].enum_items]
    check("presets: Foam and Custom only", presets == ["FOAM", "CUSTOM"], presets)
    papers = [i.identifier for i in S().bl_rna.properties["paper"].enum_items]
    check("paper: A4 and Letter only", papers == ["A4", "LETTER"], papers)
    check("Pieces wanted capped at 3", S().bl_rna.properties["target_pieces"].hard_max == 3)
    check("names differ from the full version", const.OPERATOR == "patternflat_lite" and const.TAB == "PatternFlat Lite"
          and const.SETTINGS == "patternflat_lite_settings" and core.TOKEN == "patternflat_lite_token"
          and const.LAYOUT_NAME != "PatternFlat Layout", (const.OPERATOR, const.TAB, core.TOKEN))
    check("full-version link", const.FULL_URL == "https://mendbox.gumroad.com/l/patternflat")
    panels = [c for c in pl.ui.classes]
    check("panel tab PatternFlat Lite", all(c.bl_category == "PatternFlat Lite" for c in panels)
          and all(c.bl_idname.startswith("PATTERNFLAT_LITE_PT_") for c in panels))
    # ---- the core gate holds whatever a caller passes
    p = core.params('FOAM', auto_darts=True, max_darts=6, notches=True, labels=True, export_svg=True, overview=True,
                    fill_strain=True, layout_mode='SINGLE_SHEET', calibration='OFF', paper='CUSTOM', target_pieces=40,
                    build_preview=True)
    check("core.params forces the Lite values",
          not p['auto_darts'] and p['max_darts'] == 0 and not p['notches'] and not p['labels'] and not p['export_svg']
          and not p['overview'] and not p['fill_strain'] and p['layout_mode'] == 'PAGES'
          and p['calibration'] == 'EVERY_PAGE' and p['paper'] == 'A4' and p['target_pieces'] == 3
          and not p['build_preview'] and p['export_pdf'])
    check("core.params unknown preset falls back to Foam", core.params('FABRIC')['thickness_mm'] == 5.0)

    log, err = draw_panels()
    check("panels draw (empty scene)", not err, err)
    # ---- the free path: mask (doubly curved, eye holes), automatic seams, one A4 page
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lite_test.blend"))
    ob = fixtures.make("mask")
    select(ob)
    r, err = op("check")
    check("check model", r == {'FINISHED'}, err)
    r, err = op("generate")
    res = result()
    pieces = res.get("pieces") or []
    check("mask: generate", r == {'FINISHED'}, err or res.get("head"))
    check("mask: 1-3 pieces", 1 <= len(pieces) <= 3, len(pieces))
    check("mask: no darts", all(pc["darts"] == 0 for pc in pieces), [pc["darts"] for pc in pieces])
    check("mask: one sheet", res.get("sheets") == 1, res.get("head"))
    check("mask: no strain colours on the model", not any(a.name.startswith("PatternFlat") for a in ob.data.attributes),
          [a.name for a in ob.data.attributes])
    check("mask: no layout preview object", not any(o.name.startswith("PatternFlat") for o in bpy.data.objects),
          [o.name for o in bpy.data.objects])
    cache = core.cached(bpy.context)
    drawn = []
    if cache is not None:
        pages, _ = core.layout(cache, core.params('FOAM'))
        drawn = [pr for pg in pages for pr in pg['prims']]
    bad = [pr[:4] for pr in drawn if (pr[0] == 'poly' and pr[3] in ('notch', 'dart'))
           or (pr[0] == 'text' and re.match(r"^[A-Z][0-9]+$", str(pr[3])))]
    check("mask: no darts, notches or edge labels drawn", drawn and not bad, bad[:3])
    folder = os.path.join(OUT, "mask_a4")
    S().export_dir = folder
    r, err = op("export")
    fs = files(folder)
    check("mask: export", r == {'FINISHED'}, err or result().get("head"))
    check("mask: PDF only, no SVG", fs == ["mask_pattern.pdf"], fs)
    if fs:
        pdf = os.path.join(folder, fs[0])
        c = pdfcheck.check(pdf)
        check("mask: PDF valid, 1 page", not c['errors'] and c['pages'] == 1, c)
        box = c['boxes'][0] if c['boxes'] else (0, 0)
        check("mask: A4 page", abs(box[0] - 595.28) < 1 and abs(box[1] - 841.89) < 1, box)
        data = open(pdf, "rb").read()
        import zlib
        txt = "".join(zlib.decompress(s).decode("latin-1") for s in re.findall(rb"stream\n(.*?)\nendstream", data, re.S))
        sq = 50.0 * 72 / 25.4
        has_sq = any(abs(float(w) - sq) < 0.05 and abs(float(h) - sq) < 0.05
                     for w, h in re.findall(r"[-\d.]+ [-\d.]+ ([-\d.]+) ([-\d.]+) re", txt))
        check("mask: 50 mm calibration square on the page", has_sq and "(50 mm)" in txt)
        check("mask: footer says PatternFlat Lite", "PatternFlat Lite" in txt)
    # Letter
    S().paper = 'LETTER'
    folder = os.path.join(OUT, "mask_letter")
    S().export_dir = folder
    r, err = op("export")
    fs = [f for f in files(folder) if f == "mask_pattern.pdf"]
    if fs:
        c = pdfcheck.check(os.path.join(folder, fs[0]))
        check("mask: US Letter page", r == {'FINISHED'} and c['pages'] == 1 and c['boxes']
              and abs(c['boxes'][0][0] - 612) < 1 and abs(c['boxes'][0][1] - 792) < 1, c['boxes'])
    else:
        check("mask: US Letter page", False, err)
    S().paper = 'A4'
    # ---- gate at Export: page settings, allowance and hem can change after Generate; still one page only
    for label, kw in (("margin and gap", dict(margin_mm=30.0, gap_mm=30.0)),
                      ("allowance and hem", dict(allowance_mm=50.0, hem_mm=100.0))):
        for k_, v_ in kw.items():
            setattr(S(), k_, v_)
        folder2 = os.path.join(OUT, "mask_gate_" + label.split()[0])
        S().export_dir = folder2
        r, err = op("export")
        check("mask: export refused, %s need more pages" % label, r == {'ERROR'} and "one page" in err
              and not files(folder2), (err[:120], files(folder2)))
        for k_ in kw:
            S().property_unset(k_)
    S().export_dir = folder
    r, err = op("export")
    check("mask: export works again with the page settings back", r == {'FINISHED'}, err)
    # ---- gate for scripts: a settings dict changed after core.params() is gated again at every entry point
    paid = dict(auto_darts=True, max_darts=6, notches=True, labels=True, overview=True, fill_strain=True,
                layout_mode='SINGLE_SHEET', paper='CUSTOM', custom_w_mm=2000.0, custom_h_mm=2000.0, calibration='OFF',
                export_svg=True, build_preview=True, target_pieces=40)
    cache = core.cached(bpy.context)
    q = core.params('FOAM')
    q.update(paid)
    pages, _ = core.layout(cache, q)
    check("script: changed settings dict is gated by core.layout", q['auto_darts'] is False and q['notches'] is False
          and q['paper'] == 'A4' and q['target_pieces'] == 3 and q['layout_mode'] == 'PAGES'
          and [pg['kind'] for pg in pages] == ['sheet'] and abs(pages[0]['size'][0] - 210.0) < 0.01, q['paper'])
    from patternflat_lite.pattern import draw as lite_draw
    q = dict(core.params('FOAM'), **paid)
    pages, _ = lite_draw.pages(cache['exports'], cache['seams'], q, "mask", (), cache['model'], None)
    prims = [pr for pg in pages for pr in pg['prims']]
    bad = [pr[:4] for pr in prims if (pr[0] == 'poly' and (pr[3] in ('notch', 'dart', 'strain') or len(pr) > 4 and pr[4]))
           or (pr[0] == 'text' and re.match(r"^[A-Z][0-9]+$", str(pr[3])))]
    check("script: draw.pages called directly is gated too", [pg['kind'] for pg in pages] == ['sheet'] and not bad
          and abs(pages[0]['size'][0] - 210.0) < 0.01 and any(pr[0] == 'rect' and pr[-1] == 'cal50' for pr in prims),
          ([pg['kind'] for pg in pages], bad[:3]))
    q = dict(dict(core.params('FOAM'), **paid), target_pieces=0)
    try:
        r2 = core.run(bpy.context, [ob], q)
        check("script: core.run with a changed dict stays Lite", r2['darts_total'] == 0 and r2['pages'] == 1
              and q['auto_darts'] is False and len(r2['pieces']) <= 3
              and not any(a.name.startswith("PatternFlat") for a in ob.data.attributes)
              and not any(o.name.startswith("PatternFlat") for o in bpy.data.objects), r2['head'])
    except Exception as ex:
        check("script: core.run with a changed dict stays Lite", False, repr(ex)[:160])
    pat = os.path.join(ROOT, "patternflat_lite", "pattern")
    check("modules of paid features are not shipped", not any(os.path.exists(os.path.join(pat, m + ".py"))
                                                              for m in ("svgout", "heat", "overview")))
    log, err = draw_panels()
    ops_drawn = {x[1] for x in log if x[0] == "operator"}
    check("panels draw (with a result)", not err and "wm.url_open" in ops_drawn and "patternflat_lite.export" in ops_drawn,
          err)
    check("panel note names the full-version features",
          "full version adds darts" in " ".join(x[1] for x in log if x[0] == "label"))
    # calibration page
    r, err = op("calibration_page")
    check("calibration page", r == {'FINISHED'} and os.path.isfile(os.path.join(folder, "calibration_a4.pdf")), err)
    # suggest seams writes seams, generate uses them
    r, err = op("suggest_seams")
    check("suggest seams", r == {'FINISHED'} and any(e.use_seam for e in ob.data.edges), err)

    # ---- flat plate 150 x 100 mm: 1 piece
    reset()
    fixtures.scene_mm()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lite_plate.blend"))
    ob = plane("plate", 150.0, 100.0)
    select(ob)
    r, err = op("generate")
    res = result()
    check("plate: 1 piece", r == {'FINISHED'} and len(res.get("pieces") or []) == 1, err or res.get("head"))
    folder = os.path.join(OUT, "plate")
    S().export_dir = folder
    r, err = op("export")
    check("plate: export", r == {'FINISHED'}, err)
    pdf = os.path.join(folder, "plate_pattern.pdf")
    if os.path.isfile(pdf):
        import zlib
        txt = "".join(zlib.decompress(s).decode("latin-1")
                      for s in re.findall(rb"stream\n(.*?)\nendstream", open(pdf, "rb").read(), re.S))
        MM = 25.4 / 72
        best = (0.0, 0.0)              # the largest closed outline is the plate: area and outline length, any rotation
        for path in re.findall(r"((?:[-\d.]+ [-\d.]+ [ml] ?)+)h S", txt):
            pts = [(float(a) * MM, float(b) * MM) for a, b in re.findall(r"([-\d.]+) ([-\d.]+) [ml]", path)]
            nxt = pts[1:] + pts[:1]
            area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, nxt))) / 2
            best = max(best, (area, sum(((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 for a, b in zip(pts, nxt))))
        check("plate: 150 x 100 mm at real size in the PDF", abs(best[0] - 15000.0) < 15.0 and abs(best[1] - 500.0) < 0.5,
              "area %.1f mm2, outline %.2f mm" % best)
        rects = [(float(w) * MM, float(h) * MM) for w, h in re.findall(r"[-\d.]+ [-\d.]+ ([-\d.]+) ([-\d.]+) re S", txt)]
        check("plate: 50 mm and 2 in squares exact, 100 mm / 4 in ruler",
              any(abs(w - 50.0) < 0.01 and abs(h - 50.0) < 0.01 for w, h in rects)
              and any(abs(w - 50.8) < 0.01 and abs(h - 50.8) < 0.01 for w, h in rects)
              and "(100 mm)" in txt and "(4 in)" in txt and " cm" not in txt, rects)
    else:
        check("plate: 150 x 100 mm at real size in the PDF", False, files(folder))

    # ---- gate: more than 3 pieces (helmet at real size)
    reset()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lite_helmet.blend"))
    ob = fixtures.make("helmet")
    select(ob)
    S().use_target_size = True
    S().target_mm = 150.0
    r, err = op("generate")
    res = result()
    check("helmet: refused, more than 3 pieces", r == {'ERROR'} and "up to 3 pieces" in err, err[:160])
    check("helmet: Result names the full version", "full version" in " ".join(res.get("messages", [])))
    check("helmet: no cached result, export disabled", core.cached(bpy.context) is None
          and not bpy.ops.patternflat_lite.export.poll())
    check("helmet: scene unchanged", not any(a.name.startswith("PatternFlat") for a in ob.data.attributes)
          and len(bpy.data.objects) == 1, [o.name for o in bpy.data.objects])

    # ---- gate: more than one page (bracer at its real 200 mm length: the unrolled piece is wider than A4)
    reset()
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lite_bracer.blend"))
    ob = fixtures.make("bracer", seams=True)
    select(ob)
    r, err = op("generate")
    check("bracer 200 mm: refused, needs more than one page", r == {'ERROR'} and "one page" in err, err[:160])
    # smaller: fits one page
    S().use_target_size = True
    S().target_mm = 70.0
    r, err = op("generate")
    res = result()
    check("bracer 70 mm: 1 piece on one page", r == {'FINISHED'} and len(res.get("pieces") or []) == 1
          and res.get("sheets") == 1, err or res.get("head"))

    # ---- coexistence with the full version
    if os.path.isfile(os.path.join(PRO_DIR, "patternflat", "__init__.py")):
        sys.path.insert(0, PRO_DIR)
        import patternflat as pf
        try:
            reset()
            pf.register()
            check("both enabled: both operator sets", hasattr(bpy.types.Scene, "patternflat_settings")
                  and hasattr(bpy.types.Scene, "patternflat_lite_settings")
                  and "generate" in dir(bpy.ops.patternflat) and "generate" in dir(bpy.ops.patternflat_lite))
            bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "lite_both.blend"))
            ob = fixtures.make("mask")
            select(ob)
            r1, e1 = op("generate")
            try:
                r2 = bpy.ops.patternflat.generate()
                e2 = ""
            except RuntimeError as ex:
                r2, e2 = {'ERROR'}, str(ex)
            check("both enabled: both generate", r1 == {'FINISHED'} and r2 == {'FINISHED'}, e1 + e2)
            lite_res, pro_res = result(), json.loads(bpy.context.scene.patternflat_result or "{}")
            check("both enabled: separate results", lite_res.get("head") and pro_res.get("head")
                  and bpy.context.scene.get("patternflat_lite_token") and bpy.context.scene.get("patternflat_token"))
            r1, e1 = op("export")
            check("both enabled: Lite still exports after the full Generate", r1 == {'FINISHED'}, e1)
            # a scene saved by the full version with paid settings, opened when only Lite is enabled
            ps = bpy.context.scene.patternflat_settings
            ps.preset = 'FABRIC'
            ps.layout_mode = 'SINGLE_SHEET'
            ps.paper = 'CUSTOM'
            ps.target_pieces = 40
            bpy.ops.wm.save_mainfile()
            pf.unregister()
            check("full version disabled: Lite still works", "generate" in dir(bpy.ops.patternflat_lite)
                  and op("generate")[0] == {'FINISHED'})
            bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT, "lite_both.blend"))
            sc = bpy.context.scene
            check("full-version file in Lite: no cached result, full-version token kept",
                  core.cached(bpy.context) is None and sc.get("patternflat_token"), sorted(sc.keys()))
            select(bpy.data.objects["mask"])
            S().export_dir = os.path.join(OUT, "from_full")
            r1, e1 = op("generate")
            res = result()
            r2, e2 = op("export")
            c = pdfcheck.check(os.path.join(OUT, "from_full", "mask_pattern.pdf")) if r2 == {'FINISHED'} else {}
            check("full-version file in Lite: Lite limits hold", r1 == {'FINISHED'} and S().preset == 'FOAM'
                  and S().paper == 'A4' and 1 <= len(res.get("pieces") or []) <= 3
                  and all(pc["darts"] == 0 for pc in res["pieces"]) and c.get('pages') == 1
                  and files(os.path.join(OUT, "from_full")) == ["mask_pattern.pdf"], (e1 + e2, res.get("head")))
        except Exception:
            traceback.print_exc()
            check("coexistence run", False, "exception")
    else:
        print("SKIP coexistence: no full version at", PRO_DIR)

    reset()
    pl.unregister()
    check("unregister clean", not hasattr(bpy.types.Scene, "patternflat_lite_settings"))


try:
    main()
except Exception:
    traceback.print_exc()
    check("test run", False, "exception")
ok = all(results)
print("ADDON %s %s: %d/%d checks" % (VER, "PASS" if ok else "FAIL", sum(results), len(results)), flush=True)
