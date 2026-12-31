# SPDX-License-Identifier: GPL-3.0-or-later
"""Names and algorithm constants in one place."""
import os
import re
try:
    import tomllib
except ImportError:          # plain python3 < 3.11 (pure tests only)
    tomllib = None

HERE = os.path.dirname(os.path.abspath(__file__))


def _manifest():
    try:
        with open(os.path.join(HERE, "blender_manifest.toml"), "rb") as fh:
            return tomllib.load(fh)
    except (OSError, AttributeError, ValueError):
        return {}


_M = _manifest()
ADDON_ID = _M.get("id", "patternflat_lite")
STORE_NAME = _M.get("name", "PatternFlat Lite - 3D Model to Paper/Foam Pattern (Free)")
ADDON_NAME = "PatternFlat Lite"
VERSION = _M.get("version", "?")
_KEY = re.sub(r"[^a-z0-9_]", "_", ADDON_ID.lower())
TAB = ADDON_NAME
SETTINGS = _KEY + "_settings"
RESULT = _KEY + "_result"
OPERATOR = _KEY
CLASS_PREFIX = _KEY.upper()

OUTLINE_SIMPLIFY_MM = 0.05
CAL_MM = 50.0
CAL_IN_MM = 50.8
TMP_PREFIX = "PatternFlatLite_tmp"

# Presets (spec 4.2). FOAM_STRAIN_PCT is the one place of the foam limit: the paper build (spec 9.5) decides
# between 3 % and 4 %; the prototype report proposes 4 %, the spec starts at 3 %.
FOAM_STRAIN_PCT = 3.0
FABRIC_STRAIN_PCT = 8.0
PRESETS = {
    'FOAM': dict(thickness_mm=5.0, max_strain_pct=FOAM_STRAIN_PCT, allowance_mm=0.0, hem_mm=0.0),
}
PRESET_KEYS = ('thickness_mm', 'max_strain_pct', 'allowance_mm', 'hem_mm')

MAX_OBJECTS = 8
# Default of "Max faces" (triangles after modifiers). Measured 2026-11-22 on the demon mask (README, Performance):
# Generate took 35.8 s at 4 918 triangles (as downloaded), and subdivided then decimated: 58.2 s at 8 000,
# 208.6 s at 20 000, 417.4 s at 30 000 (rule: 30 000 unless that takes over 90 s, else 20 000); 653 s at 74 500.
MAX_FACES_DEFAULT = 20000
# "Simplify copy": the Decimate modifier of the copy aims at this many triangles. 8 000 gave 338 pieces on the
# subdivided demon mask; the real demon decimated to 2 500 gave 88 pieces at 3 % (112 at 4 918), and the real
# downloaded cosplay models are 1 700 - 7 000 triangles, so 5 000 keeps their detail and cuts dense AI meshes.
SIMPLIFY_TARGET_FACES = 5000
# more automatic pieces than this on one object: a warning that points to Simplify copy and the strain limit
MANY_PIECES_WARN = 60
# Hem and allowance on the edges of a HOLE (eye holes of a mask, cut-outs) are clamped to this share of the
# hole's smaller side, so a 15 mm fabric hem cannot close a 20 mm eye hole (see README, deviations).
HOLE_ALLOW_SHARE = 0.25
LAYOUT_NAME = "PatternFlat Lite Layout"

# automatic seams on a coarse mesh: triangles split 1 -> 4 while the median edge is longer than REFINE_MM and the
# temp mesh stays within REFINE_FACES triangles (stair steps on the cut lines shrink with the edge length)
REFINE_MM = 5.0
REFINE_FACES = 48000   # 12000 skipped every mesh over 3000 triangles (stairs 6-7 mm on a 5k-triangle helmet)

# "Pieces wanted": the split rounds never take the number of pieces past this x the wanted count
SPLIT_WANTED_FACTOR = 2
# merge rounds of the automatic pieces (core._merge_pieces): tries per piece, and the crease angle (degrees) over
# which two pieces are not joined when most of their common border is that sharp
MERGE_TRIES = 8
# and the caps of the merge rounds as a whole: tries, and seconds after which no new try starts (a try flattens a
# union and does work on the whole mesh; without caps a 75k-triangle sculpt ran thousands of tries)
MERGE_MAX_TRIES = 3000
MERGE_SECONDS = 20.0
MERGE_CREASE_DEG = 40.0
# a strip narrower than this (2 x area / outline, mm) is joined across a sharp crease too: the side wall of a raised
# band or the rim of a slit is not worth a piece of its own
MERGE_STRIP_MM = 12.0
# a piece under this area (mm2) is a crumb: the piece that takes it in is judged by the 95 % strain alone
DETAIL_MM2 = 150.0


# ---------------------------------------------------------------- PatternFlat Lite
FULL_URL = "https://mendbox.gumroad.com/l/patternflat"
LITE_MAX_PIECES = 3          # pieces per model (object), for the UI texts
LITE_PAPERS = ('A4', 'LETTER')
LITE_NOTE = ("Lite: up to %d pieces per model on one A4 or Letter PDF page. The full version adds darts, notches, "
             "edge labels, the strain colour map, SVG, multi-page tiling with an overview page, Fabric and Cardboard "
             "presets and any number of pieces." % LITE_MAX_PIECES)
