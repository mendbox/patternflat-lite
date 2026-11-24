# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings and operators of PatternFlat Lite (generated from PatternFlat by tools/build_lite.py; do not edit)."""
import json
import os
import time
import traceback

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty
from bpy.types import Operator, PropertyGroup

from . import const, core

_GUARD = [False]          # True while a preset writes its values: the value updates must not switch to Custom


def _preset_update(self, context):
    if _GUARD[0] or self.preset == 'CUSTOM':
        return
    _GUARD[0] = True
    try:
        for k, v in const.PRESETS[self.preset].items():
            setattr(self, k, v)
    finally:
        _GUARD[0] = False


def _value_update(self, context):
    if _GUARD[0]:
        return
    if self.preset != 'CUSTOM':
        vals = const.PRESETS[self.preset]
        if any(abs(getattr(self, k) - vals[k]) > 1e-6 for k in const.PRESET_KEYS):
            _GUARD[0] = True
            try:
                self.preset = 'CUSTOM'
            finally:
                _GUARD[0] = False


AXES = [(a, a, "World %s axis" % a) for a in ('Z', '-Z', 'Y', '-Y', 'X', '-X')]


class PatternFlatLiteSettings(PropertyGroup):
    # Model
    use_modifiers: BoolProperty(name="Use modifiers", default=True,
                                description="Use the evaluated mesh (modifiers applied). Seams on the base mesh are "
                                            "carried through by Mirror, Subdivision and similar modifiers")
    use_target_size: BoolProperty(name="Target size", default=False,
                                  description="Ignore scene units and set the size of the model's longest side below")
    target_mm: FloatProperty(name="Longest side (mm)", default=300.0, min=10.0, max=5000.0,
                             description="Longest side of the model in millimeters")
    max_faces: IntProperty(name="Max faces", default=const.MAX_FACES_DEFAULT, min=1000, max=1000000,
                           description="Refuse to run above this many faces after triangulation. The time grows with "
                                       "the detail of the model: a sculpted mask took 36 s at 5 000 triangles, "
                                       "3.5 minutes at 20 000 and 11 minutes at 75 000. For a dense model press "
                                       "Simplify copy instead of raising this")
    # Material
    preset: EnumProperty(name="Material", default='FOAM', update=_preset_update,
                         description="Fills thickness, strain limit and allowances. Changing a value below switches "
                                     "to Custom. The full version adds Fabric and Cardboard presets",
                         items=[('FOAM', "Foam", "EVA foam: 5 mm, strain limit %g %%, no allowance (butt joints)"
                                 % const.FOAM_STRAIN_PCT),
                                ('CUSTOM', "Custom", "Your own values")])
    thickness_mm: FloatProperty(name="Thickness (mm)", default=5.0, min=0.0, max=50.0, update=_value_update,
                                description="Material thickness. The surface is moved by half of it along the normals "
                                            "before flattening")
    surface_ref: EnumProperty(name="Model surface", default='OUTER',
                              description="Which skin of the material the model is",
                              items=[('OUTER', "Outer", "The model is the outer skin; the pattern is taken from the "
                                                        "middle of the material (shift inward)"),
                                     ('INNER', "Inner", "The model is the inner skin (shift outward)"),
                                     ('NONE', "None", "No shift")])
    allowance_mm: FloatProperty(name="Seam allowance (mm)", default=0.0, min=0.0, max=50.0, update=_value_update,
                                description="Seam allowance added outside every seam. 0 for foam butt joints")
    hem_mm: FloatProperty(name="Hem (mm)", default=0.0, min=0.0, max=100.0, update=_value_update,
                          description="Extra margin on open edges of the model (not seams). On the edges of a hole it "
                                      "is limited to a quarter of the hole's smaller side")
    allowance_join: EnumProperty(name="Corners", default='MITER', description="Corner style of the allowance outline",
                                 items=[('MITER', "Miter", "Sharp corners, cut when too long"),
                                        ('ROUND', "Round", "Round corners")])
    miter_limit: FloatProperty(name="Miter limit", default=2.5, min=1.1, max=10.0,
                               description="Miter length limit (times the allowance); longer corners are cut")
    # Seams and distortion
    auto_seams_if_none: BoolProperty(name="Automatic seams if none", default=True,
                                     description="If the mesh has no seams, create seams automatically for this run "
                                                 "(the mesh is not changed)")
    target_pieces: IntProperty(name="Pieces wanted", default=0, min=0, max=const.LITE_MAX_PIECES,
                               description="Wanted number of pieces for Suggest seams and automatic seams. 0 = decide "
                                           "from the shape")
    max_strain_pct: FloatProperty(name="Strain limit (%)", default=const.FOAM_STRAIN_PCT, min=0.5, max=30.0,
                                  update=_value_update,
                                  description="Largest allowed stretch or compression of a piece, in percent (95th "
                                              "percentile, area weighted)")
    # Pieces
    label_pt: FloatProperty(name="Text size (pt)", default=8.0, min=5.0, max=24.0, description="Text size on the sheets")
    up_axis: EnumProperty(name="Up axis", default='Z', items=AXES,
                          description="World axis that the up arrow of every piece follows")
    detect_pairs: BoolProperty(name="Detect pairs", default=True, description="Detect identical and mirror-image pieces")
    # Layout
    paper: EnumProperty(name="Paper", default='A4', description="Paper size",
                        items=[('A4', "A4", "210 x 297 mm"), ('LETTER', "Letter", "8.5 x 11 in")])
    orientation: EnumProperty(name="Orientation", default='AUTO', description="Page orientation",
                              items=[('AUTO', "Auto", "Tries both and keeps the one with fewer sheets"),
                                     ('PORTRAIT', "Portrait", ""), ('LANDSCAPE', "Landscape", "")])
    margin_mm: FloatProperty(name="Margin (mm)", default=10.0, min=0.0, max=30.0,
                             description="Unprintable margin on every side")
    gap_mm: FloatProperty(name="Gap (mm)", default=6.0, min=0.0, max=30.0, description="Space between pieces")
    keep_up: BoolProperty(name="Keep up arrows up", default=True,
                          description="Rotate every piece so its up arrow points to the top of the sheet. Off: pieces "
                                      "may turn by 90 degrees to save paper")
    # Export
    export_dir: StringProperty(name="Folder", default="//patternflat_lite/", subtype='DIR_PATH',
                               description="Folder for the files")
    export_name: StringProperty(name="Name", default="",
                                description="File name prefix. Empty: name of the active object")


SETTINGS_KEYS = [k for k in PatternFlatLiteSettings.__annotations__]


def settings(context):
    return getattr(context.scene, const.SETTINGS)


def params_from(context):
    s = settings(context)
    over = {}
    for k in SETTINGS_KEYS:
        v = getattr(s, k)
        over[k] = set(v) if k == 'overview_views' else v
    preset = over.pop('preset')
    p = core.params(preset if preset != 'CUSTOM' else 'FOAM', **over)
    p['preset'] = preset
    return p


def set_result(context, res=None, **kw):
    if res is None:
        res = dict(ok=kw.pop('ok', False))
    setattr(context.scene, const.RESULT, core.result_json(res, kw or None))


def result(context):
    raw = getattr(context.scene, const.RESULT, "")
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _mesh_poll(cls, context):
    ob = context.active_object
    if ob is None or ob.type != 'MESH' or context.mode != 'OBJECT':
        cls.poll_message_set("Select a mesh object in Object Mode.")
        return False
    return True


def _fail(op, context, text, head="Error"):
    op.report({'ERROR'}, text)
    set_result(context, ok=False, head=head, messages=[text])
    return {'CANCELLED'}


class PATTERNFLATLITE_OT_check(Operator):
    bl_idname = const.OPERATOR + ".check"
    bl_label = "Check model"
    bl_description = "Size in mm, faces, seams and problems of the selected mesh. Changes nothing"

    @classmethod
    def poll(cls, context):
        return _mesh_poll(cls, context)

    def execute(self, context):
        p = params_from(context)
        objs, skipped = core.mesh_objects(context)
        lines, warns = [], []
        try:
            for ob in objs[:const.MAX_OBJECTS]:
                ln, w = core.check(context, ob, p)
                pre = (ob.name + ": ") if len(objs) > 1 else ""
                lines += [pre + x for x in ln]
                warns += [pre + x for x in w]
        except Exception as ex:          # never leave an exception in the user's console
            traceback.print_exc()
            return _fail(self, context, "Check failed: %s" % ex)
        if len(objs) > const.MAX_OBJECTS:
            warns.append("Select at most %d objects." % const.MAX_OBJECTS)
        if skipped:
            warns.append("Ignored, not a mesh: %s" % ", ".join(skipped))
        head = "Check: %s" % (objs[0].name if len(objs) == 1 else "%d objects" % len(objs))
        set_result(context, ok=not warns, head=head, messages=lines, warnings=warns)
        self.report({'INFO'}, lines[0] if lines else head)
        return {'FINISHED'}


class PATTERNFLATLITE_OT_suggest_seams(Operator):
    bl_idname = const.OPERATOR + ".suggest_seams"
    bl_label = "Suggest seams"
    bl_description = "Mark seams on the mesh from its shape (Blender seams you can edit). One undo step"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not _mesh_poll(cls, context):
            return False
        if not len(context.active_object.data.polygons):
            cls.poll_message_set("The mesh has no faces.")
            return False
        return True

    def invoke(self, context, event):
        if any(e.use_seam for e in context.active_object.data.edges):
            return context.window_manager.invoke_confirm(self, event, title="Replace existing seams?",
                                                         message="The seams of the mesh are replaced.",
                                                         confirm_text="Replace") \
                if bpy.app.version >= (4, 1, 0) else context.window_manager.invoke_confirm(self, event)
        return self.execute(context)

    def execute(self, context):
        ob = context.active_object
        p = params_from(context)
        wm = context.window_manager
        wm.progress_begin(0, 100)
        t0 = time.perf_counter()
        try:
            n, pieces = core.suggest(context, ob, p)
        except core.PFError as ex:
            return _fail(self, context, str(ex))
        except Exception as ex:
            traceback.print_exc()
            return _fail(self, context, "Suggest seams failed in %s: %s" % (core.STAGE[0], ex))
        finally:
            wm.progress_end()
        head = "Seams: %d edges marked, %d pieces" % (n, pieces)
        set_result(context, ok=True, head=head, seconds=round(time.perf_counter() - t0, 2),
                   messages=["Edit them in Edit Mode, then Generate."])
        self.report({'INFO'}, head)
        return {'FINISHED'}


def tri_count(context, ob, use_modifiers=True):
    """Triangles of a mesh object after triangulation, with its modifiers (as shown in the viewport) or without.
    Cheap: counts only, no mesh copy (the sidebar calls it at every redraw)."""
    me = ob.data
    if use_modifiers and ob.modifiers:
        me = ob.evaluated_get(context.evaluated_depsgraph_get()).data
    return max(len(me.loops) - 2 * len(me.polygons), 0)


class PATTERNFLATLITE_OT_simplify_copy(Operator):
    bl_idname = const.OPERATOR + ".simplify_copy"
    bl_label = "Simplify copy"
    bl_description = ("Make a copy of the active object with a Decimate modifier (about %d triangles), hide the "
                      "original and select the copy. Nothing is applied: change the Ratio of the modifier for more "
                      "or less detail. One undo step" % const.SIMPLIFY_TARGET_FACES)
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not _mesh_poll(cls, context):
            return False
        if not len(context.active_object.data.polygons):
            cls.poll_message_set("The mesh has no faces.")
            return False
        return True

    def execute(self, context):
        ob = context.active_object
        s = settings(context)
        try:
            tris = tri_count(context, ob, True)
        except Exception as ex:
            traceback.print_exc()
            return _fail(self, context, "Simplify copy failed: %s" % ex)
        if tris <= const.SIMPLIFY_TARGET_FACES * 1.05:   # 5 % slack: Decimate can land a little above the target
            text = "%s has %d triangles: nothing to simplify (the copy aims at %d)." % (
                ob.name, tris, const.SIMPLIFY_TARGET_FACES)
            msgs = [text]
            if not s.use_modifiers and tri_count(context, ob, False) > s.max_faces:
                s.use_modifiers = True       # the modifiers already reduce the mesh; Generate must see them
                msgs.append("'Use modifiers' was switched on: with its modifiers the model is light enough.")
            self.report({'INFO'}, " ".join(msgs))
            set_result(context, ok=True, head="Simplify copy: not needed", messages=msgs)
            return {'FINISHED'} if len(msgs) > 1 else {'CANCELLED'}
        new = None
        try:
            new = ob.copy()                  # modifiers, materials, transform and parent are kept
            new.data = ob.data.copy()        # own mesh: Suggest seams on the copy must not mark the original
            new.name = ob.name + " simplified"
            cols = [c for c in ob.users_collection if c.library is None and not getattr(c, "override_library", None)]
            for col in (cols or [context.scene.collection]):
                col.objects.link(new)
            mod = new.modifiers.new("PatternFlat Lite Simplify", 'DECIMATE')
            mod.decimate_type = 'COLLAPSE'
            mod.ratio = const.SIMPLIFY_TARGET_FACES / tris
            new.hide_viewport = False        # a hidden or unselectable original must not give an invisible copy
            new.hide_select = False
            new.hide_set(False)
        except Exception as ex:
            traceback.print_exc()
            if new is not None:
                me = new.data
                bpy.data.objects.remove(new)
                if me is not None and me.users == 0 and me is not ob.data:
                    bpy.data.meshes.remove(me)
            return _fail(self, context, "Simplify copy failed: %s" % ex)
        for o in context.selected_objects:
            o.select_set(False)
        ob.hide_set(True)
        msgs = ["Decimate ratio %.3f on the copy, nothing applied." % mod.ratio,
                "Original hidden (Option H shows it).", "Now press Generate pattern."]
        if new.name in context.view_layer.objects:
            new.select_set(True)
            context.view_layer.objects.active = new
        if not s.use_modifiers:              # Generate would not see the Decimate modifier
            s.use_modifiers = True
            msgs.insert(1, "'Use modifiers' was switched on.")
        head = "Simplify copy: %d -> about %d triangles" % (tris, const.SIMPLIFY_TARGET_FACES)
        set_result(context, ok=True, head=head, messages=msgs)
        self.report({'INFO'}, head)
        return {'FINISHED'}


_RUNNING = [False]       # one modal Generate at a time (second window, scripts)


class PATTERNFLATLITE_OT_generate(Operator):
    bl_idname = const.OPERATOR + ".generate"
    bl_label = "Generate pattern"
    bl_description = ("Flatten the selected meshes (up to %d) into real-size pattern pieces (Lite: up to %d pieces "
                      "per model, one page). One undo step" % (const.MAX_OBJECTS, const.LITE_MAX_PIECES))
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _mesh_poll(cls, context)

    def execute(self, context):
        # background, scripts and Redo: one blocking run
        p = params_from(context)
        objs, skipped = core.mesh_objects(context)
        wm = context.window_manager
        wm.progress_begin(0, 100)
        prog = lambda f, stage: wm.progress_update(int(100 * f))
        try:
            res = core.run(context, objs, p, prog)
        except core.PFError as ex:
            return _fail(self, context, str(ex), "Generate failed")
        except Exception as ex:
            traceback.print_exc()
            return _fail(self, context, "Generate failed in %s: %s" % (core.STAGE[0], ex), "Generate failed")
        finally:
            wm.progress_end()
            core.STAGE[0] = "idle"
        return self._done(context, res, skipped)

    def _done(self, context, res, skipped):
        if skipped:
            res['warnings'].insert(0, "Ignored, not a mesh: %s" % ", ".join(skipped))
        set_result(context, res)
        for w in res['warnings']:
            self.report({'WARNING'}, w)
        self.report({'INFO'}, res['head'])
        return {'FINISHED'}

    # the button in the window: the same run in steps, Esc cancels between two steps (README deviation 19)
    def invoke(self, context, event):
        if bpy.app.background or context.window is None:
            return self.execute(context)
        if _RUNNING[0]:
            self.report({'WARNING'}, "Generate is already running (Esc cancels it)")
            return {'CANCELLED'}
        p = params_from(context)
        objs, self._skipped = core.mesh_objects(context)
        # bpy.context, not `context`: the operator's context is only valid during this call
        self._gen = core.run_iter(bpy.context, objs, p, quiet=True)
        _RUNNING[0] = True
        set_result(context, ok=True, head="Generating...", messages=["Esc cancels."])
        wm = context.window_manager
        wm.progress_begin(0, 100)
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.modal_handler_add(self)
        self._status(context, "starting")
        return {'RUNNING_MODAL'}

    def _status(self, context, stage):
        ws = getattr(context, 'workspace', None)
        if ws is not None:
            ws.status_text_set(None if stage is None else
                               "PatternFlat Lite: generating (%s)... Esc to cancel" % stage)

    def _end(self, context):
        _RUNNING[0] = False
        wm = context.window_manager
        if getattr(self, '_timer', None) is not None:
            wm.event_timer_remove(self._timer)
            self._timer = None
        wm.progress_end()
        self._status(context, None)
        core.STAGE[0] = "idle"

    def cancel(self, context):
        # Blender ends the modal run itself (quit, window closed, file loaded): clean up before the data goes
        try:
            self._gen.close()
        finally:
            self._end(context)
            core.clear_cache(context)

    def modal(self, context, event):
        if event.type == 'ESC' and event.value == 'PRESS':
            try:
                self._gen.close()        # temp data removed, selection restored (finally blocks)
            finally:
                self._end(context)
            core.clear_cache(context)
            set_result(context, ok=False, head="Generate cancelled", messages=["Generate was cancelled (Esc)."])
            self.report({'WARNING'}, "Generate cancelled")
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}     # nothing else reaches the scene while it runs
        wm = context.window_manager
        t0 = time.perf_counter()
        try:
            while time.perf_counter() - t0 < 0.05:
                frac, stage = next(self._gen)
                if frac is not None:
                    wm.progress_update(int(100 * frac))
        except StopIteration as st:
            self._end(context)
            return self._done(context, st.value, self._skipped)
        except core.PFError as ex:
            self._end(context)
            return _fail(self, context, str(ex), "Generate failed")
        except Exception as ex:
            stage = core.STAGE[0]
            traceback.print_exc()
            self._end(context)
            return _fail(self, context, "Generate failed in %s: %s" % (stage, ex), "Generate failed")
        self._status(context, stage)
        return {'RUNNING_MODAL'}


class PATTERNFLATLITE_OT_export(Operator):
    bl_idname = const.OPERATOR + ".export"
    bl_label = "Export PDF"
    bl_description = ("Write the pattern as a one-page A4 or Letter PDF at real size, with the calibration "
                      "squares, into the export folder")

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            cls.poll_message_set("Switch to Object Mode.")
            return False
        if core.cached(context) is None:
            cls.poll_message_set("Run Generate pattern first.")
            return False
        return True

    def execute(self, context):
        res = core.cached(context)
        if res is None:
            return _fail(self, context, "Run Generate pattern first.")
        p, pwarn, err = core.export_params(context, res, params_from(context))
        if err:
            return _fail(self, context, err, "Export failed")
        folder = core.resolve_dir(p['export_dir'])
        if folder is None:
            return _fail(self, context, core.UNSAVED, "Export failed")
        t0 = time.perf_counter()
        try:
            files, over, warn, pages = core.export(res, p, folder, p['export_name'] or res['name'])
            warn = pwarn + warn
        except core.PFError as ex:
            return _fail(self, context, str(ex), "Export failed")
        except Exception as ex:
            traceback.print_exc()
            return _fail(self, context, "Export failed: %s" % ex, "Export failed")
        res['files'] = files
        res['export_dir'] = folder
        msgs = ["%d file%s in %s" % (len(files), "" if len(files) == 1 else "s", folder)]
        if over:
            msgs.append("overwrote %d files" % over)
        head = "Exported %d page%s" % (len(pages), "" if len(pages) == 1 else "s")
        set_result(context, res, head=head, messages=msgs, warnings=res['warnings'] + [w for w in warn if w not in res['warnings']],
                   seconds=round(time.perf_counter() - t0, 2), export_dir=folder)
        for w in pwarn:
            self.report({'WARNING'}, w)
        self.report({'INFO'}, "%s to %s" % (head, folder))
        return {'FINISHED'}


class PATTERNFLATLITE_OT_calibration_page(Operator):
    bl_idname = const.OPERATOR + ".calibration_page"
    bl_label = "Calibration page"
    bl_description = "Write a one-page PDF with the 50 mm and 2 in squares to check your printer"

    @classmethod
    def poll(cls, context):
        if context.mode != 'OBJECT':
            cls.poll_message_set("Switch to Object Mode.")
            return False
        return True

    def execute(self, context):
        p = params_from(context)
        folder = core.resolve_dir(p['export_dir'])
        if folder is None:
            return _fail(self, context, core.UNSAVED)
        try:
            path = core.calibration(p, folder)
        except core.PFError as ex:
            return _fail(self, context, str(ex))
        old = result(context) or {}
        old.update(head="Calibration page written", messages=[path, "Print at 100 % and measure the squares."],
                   files=[path], export_dir=folder, ok=True)
        setattr(context.scene, const.RESULT, json.dumps(old))
        self.report({'INFO'}, "Calibration page: %s" % path)
        return {'FINISHED'}


class PATTERNFLATLITE_OT_open_folder(Operator):
    bl_idname = const.OPERATOR + ".open_folder"
    bl_label = "Open folder"
    bl_description = "Open the export folder in the file browser of the system"

    @classmethod
    def poll(cls, context):
        folder = core.resolve_dir(settings(context).export_dir)
        if folder is None:
            cls.poll_message_set(core.UNSAVED)
            return False
        if not os.path.isdir(folder):
            cls.poll_message_set("Folder does not exist yet.")
            return False
        return True

    def execute(self, context):
        folder = core.resolve_dir(settings(context).export_dir)
        if folder is None or not os.path.isdir(folder):
            self.report({'ERROR'}, "Folder does not exist yet.")
            return {'CANCELLED'}
        bpy.ops.wm.path_open(filepath=folder)
        return {'FINISHED'}


classes = (PatternFlatLiteSettings, PATTERNFLATLITE_OT_check, PATTERNFLATLITE_OT_suggest_seams, PATTERNFLATLITE_OT_generate,
           PATTERNFLATLITE_OT_export, PATTERNFLATLITE_OT_calibration_page, PATTERNFLATLITE_OT_open_folder,
           PATTERNFLATLITE_OT_simplify_copy)


def register_props():
    setattr(bpy.types.Scene, const.SETTINGS, bpy.props.PointerProperty(type=PatternFlatLiteSettings))
    setattr(bpy.types.Scene, const.RESULT, bpy.props.StringProperty())


def unregister_props():
    delattr(bpy.types.Scene, const.RESULT)
    delattr(bpy.types.Scene, const.SETTINGS)
