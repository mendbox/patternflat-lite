# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidebar tab PatternFlat Lite (3D Viewport > N panel). Generated from PatternFlat by tools/build_lite.py."""
import textwrap

import bpy
from bpy.types import Panel

from . import feedback, upsell
from . import const, ops


class _Base:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = const.TAB


def _wrap_chars(context):
    """Characters that fit on one label line of the sidebar (about 6.5 px per character at UI scale 1)."""
    try:
        px = context.region.width / max(context.preferences.system.ui_scale, 0.5)
    except Exception:
        return 40
    return max(int((px - 50) / 6.5), 20)


def _wrapped(layout, text, width, icon='NONE'):
    """A label wrapped to the sidebar width instead of cut in the middle; the icon only on the first line."""
    lines = textwrap.wrap(str(text), width) or [""]
    for i, line in enumerate(lines):
        layout.label(text=line, icon=icon if i == 0 else 'BLANK1' if icon != 'NONE' else 'NONE')


class PATTERNFLATLITE_PT_main(_Base, Panel):
    bl_label = const.ADDON_NAME
    bl_idname = const.CLASS_PREFIX + "_PT_main"

    @feedback.below
    def draw(self, context):
        col = self.layout.column(align=True)
        if context.mode != 'OBJECT':
            col.label(text="Switch to Object Mode", icon='INFO')
        col.operator(const.OPERATOR + ".check", icon='VIEWZOOM')
        col.operator(const.OPERATOR + ".suggest_seams", icon='MOD_EDGESPLIT')
        col.separator()
        row = col.row(align=True)
        row.scale_y = 1.4
        row.operator(const.OPERATOR + ".generate", icon='UV')
        col.separator()
        row = col.row(align=True)
        row.scale_y = 1.2
        row.operator(const.OPERATOR + ".export", icon='EXPORT')
        row = col.row(align=True)
        row.operator(const.OPERATOR + ".calibration_page", icon='GRID')
        row.operator(const.OPERATOR + ".open_folder", icon='FILE_FOLDER')
        upsell.draw_locked(self.layout, "Export", "EXPORT", ("Export SVG", "Multi-Page Tiling",))
        upsell.draw_locked(self.layout, "Analyze", "COLOR", ("Strain Colour Map",))
        box = self.layout.box()
        _wrapped(box, const.LITE_NOTE, _wrap_chars(context), icon='INFO')
        upsell.draw_full(box)


class _Sub(_Base):
    bl_parent_id = const.CLASS_PREFIX + "_PT_main"
    bl_options = {'DEFAULT_CLOSED'}


class PATTERNFLATLITE_PT_result(_Base, Panel):
    bl_label = "Result"
    bl_idname = const.CLASS_PREFIX + "_PT_result"
    bl_parent_id = const.CLASS_PREFIX + "_PT_main"

    def draw(self, context):
        rep = ops.result(context)
        box = self.layout.box()
        if not isinstance(rep, dict) or not rep:
            box.label(text="Select a mesh and press Generate pattern.", icon='INFO')
            return
        col = box.column(align=True)
        width = _wrap_chars(context)
        _wrapped(col, rep.get('head', ''), width, icon='CHECKMARK' if rep.get('ok') else 'ERROR')
        for m in rep.get('messages', []):
            _wrapped(col, m, width)
        warns = rep.get('warnings', [])
        for w in warns[:8]:
            r = col.column(align=True)
            r.alert = True
            _wrapped(r, w, width, icon='ERROR')
        if len(warns) > 8:
            col.label(text="... %d more warnings (Info editor)" % (len(warns) - 8))
        for f in (rep.get('files') or [])[:3]:
            col.label(text=bpy.path.basename(f), icon='FILE')
        lim = rep.get('limit') or 0
        pieces = rep.get('pieces') or []
        for pc in pieces[:12]:
            r = col.row(align=True)
            bad = pc.get('status') != 'OK'
            r.alert = bad
            r.label(text="%d  %s" % (pc['id'], pc['name'][:18]))
            r.label(text="%.1f %%  %s" % (pc['strain_p95'], pc['status'] if bad else "OK"),
                    icon='ERROR' if bad else 'NONE')
        if len(pieces) > 12:
            col.label(text="... and %d more pieces" % (len(pieces) - 12))
        if lim and pieces:
            col.label(text="Strain limit %g %%: red pieces are over it" % lim)
        if rep.get('seconds'):
            col.label(text="%.1f s" % rep['seconds'])


class PATTERNFLATLITE_PT_model(_Sub, Panel):
    bl_label = "Model"
    bl_idname = const.CLASS_PREFIX + "_PT_model"

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.prop(s, "use_modifiers")
        c.prop(s, "use_target_size")
        r = c.row()
        r.active = s.use_target_size
        r.prop(s, "target_mm")
        c.prop(s, "max_faces")
        # Simplify copy: red while the active mesh is over Max faces (Generate would refuse it)
        over = False
        ob = context.active_object
        if ob is not None and ob.type == 'MESH' and context.mode == 'OBJECT':
            try:
                over = ops.tri_count(context, ob, s.use_modifiers) > s.max_faces
            except Exception:
                over = False
        r = c.row()
        r.alert = over
        r.operator(const.OPERATOR + ".simplify_copy", icon='MOD_DECIM')


class PATTERNFLATLITE_PT_material(_Sub, Panel):
    bl_label = "Material"
    bl_idname = const.CLASS_PREFIX + "_PT_material"
    bl_options = set()

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.row(align=True).prop(s, "preset", expand=True)
        c.prop(s, "thickness_mm")
        c.prop(s, "surface_ref")
        c.prop(s, "allowance_mm")
        c.prop(s, "hem_mm")
        r = c.row(align=True)
        r.prop(s, "allowance_join", text="")
        r.prop(s, "miter_limit")


class PATTERNFLATLITE_PT_seams(_Sub, Panel):
    bl_label = "Seams and strain"
    bl_idname = const.CLASS_PREFIX + "_PT_seams"

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.prop(s, "auto_seams_if_none")
        c.prop(s, "target_pieces")
        c.prop(s, "max_strain_pct")


class PATTERNFLATLITE_PT_pieces(_Sub, Panel):
    bl_label = "Pieces"
    bl_idname = const.CLASS_PREFIX + "_PT_pieces"

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.prop(s, "label_pt")
        c.prop(s, "up_axis")
        c.prop(s, "detect_pairs")


class PATTERNFLATLITE_PT_layout(_Sub, Panel):
    bl_label = "Page"
    bl_idname = const.CLASS_PREFIX + "_PT_layout"

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.row().prop(s, "paper", expand=True)
        c.prop(s, "orientation")
        c.prop(s, "margin_mm")
        c.prop(s, "gap_mm")
        c.prop(s, "keep_up")


class PATTERNFLATLITE_PT_export(_Sub, Panel):
    bl_label = "Export"
    bl_idname = const.CLASS_PREFIX + "_PT_export"

    def draw(self, context):
        s = ops.settings(context)
        c = self.layout.column()
        c.prop(s, "export_dir")
        c.prop(s, "export_name")


# Result last: its height changes with every run, the settings above it keep their place
classes = (PATTERNFLATLITE_PT_main, PATTERNFLATLITE_PT_model, PATTERNFLATLITE_PT_material, PATTERNFLATLITE_PT_seams,
           PATTERNFLATLITE_PT_pieces, PATTERNFLATLITE_PT_layout, PATTERNFLATLITE_PT_export, PATTERNFLATLITE_PT_result)
