#!/bin/zsh
# Build and validate dist/patternflat_lite-<version>.zip with Blender.
# BL=<blender binary> to use another Blender. Runs under the memory guard when it exists.
HERE=${0:A:h}
PKG="$HERE/patternflat_lite"
BL=${BL:-/Applications/Blender.app/Contents/MacOS/Blender}
GUARD=$HOME/Projects/ai3d-gen/memguard.sh
run() { if [[ -x $GUARD ]]; then "$GUARD" 6 "$BL" "$@"; else "$BL" "$@"; fi }
VER=$(sed -n 's/^version = "\(.*\)"/\1/p' "$PKG/blender_manifest.toml")
ZIP="$HERE/dist/patternflat_lite-$VER.zip"
mkdir -p "$HERE/dist"; rm -f "$ZIP"
find "$PKG" -name __pycache__ -type d -prune -exec rm -rf {} +
run -b --factory-startup --command extension build --source-dir "$PKG" --output-dir "$HERE/dist" || exit 1
run -b --factory-startup --command extension validate "$ZIP" || { rm -f "$ZIP"; exit 1 }
bad=$(unzip -Z1 "$ZIP" | grep -vE '\.(py|toml)$|(^|/)LICENSE$')
[[ -n $bad ]] && { echo "NON-TEXT files in the zip: $bad"; exit 1 }
# release check (maintainer checkout only): a zip that does not pass is deleted
CHECK="$HERE/../tools/check_lite.py"
if [[ -f $CHECK ]]; then
  PAID=${PAID:-$(ls "$HERE"/../patternflat-release/*/patternflat-[0-9]*.zip 2>/dev/null | sort -V | tail -1)}
  python3 "$CHECK" "$ZIP" --rules "$HERE/../patternflat/lite_rules.toml" --paid "$PAID" || { rm -f "$ZIP"; exit 1 }
fi
echo "BUILT $ZIP ($(stat -f %z "$ZIP") bytes, $(unzip -Z1 "$ZIP" | wc -l | tr -d ' ') files)"
