# SPDX-License-Identifier: GPL-3.0-or-later
"""PatternFlat Lite: real-size foam and paper patterns (one PDF page) from 3D models. Mendbox Studio.
Generated from PatternFlat by tools/build_lite.py: do not edit."""
try:
    import bpy
except ImportError:          # plain python3: the pure modules under pattern/ are tested without Blender
    bpy = None

if bpy is not None:
    from bpy.app.handlers import persistent

    from . import core, ops, ui, upsell

    _classes = ops.classes + upsell.classes + ui.classes

    @persistent
    def _on_load(_dummy):
        core._CACHE.clear()          # a result belongs to the file it was made in
    # Undo / redo: core.cached() compares the scene token written by Generate (part of its undo step) with the
    # result's token, so an undone Generate cannot be exported and a redo makes it available again.

    def register():
        for c in _classes:
            bpy.utils.register_class(c)
        ops.register_props()
        if _on_load not in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.append(_on_load)

    def unregister():
        if _on_load in bpy.app.handlers.load_post:
            bpy.app.handlers.load_post.remove(_on_load)
        core._CACHE.clear()
        ops.unregister_props()
        for c in reversed(_classes):
            bpy.utils.unregister_class(c)
