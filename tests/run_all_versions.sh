#!/bin/zsh
# Usage: tests/run_all_versions.sh [out dir]   Runs tests/test_lite.py on Blender 4.2, 4.5, 5.2 and 5.3, one after another,
# each under the memory guard and only while no other background Blender runs. ONLY="5.2" limits it to one version.
O=${1:-/tmp/patternflat-lite-test}; D=${0:A:h}
typeset -A BL
BL=(4.2 ~/Applications/blender-versions/Blender-4.2.23.app/Contents/MacOS/Blender
    4.5 ~/Applications/blender-versions/Blender-4.5.14.app/Contents/MacOS/Blender
    5.2 ~/Applications/blender-versions/Blender-5.2.5.app/Contents/MacOS/Blender
    5.3 /Applications/Blender.app/Contents/MacOS/Blender)
GUARD=$HOME/Projects/ai3d-gen/memguard.sh
bg_blender() { for p in $(pgrep -x Blender); do ps -o args= -p $p 2>/dev/null | grep -q -- " -b" && return 0; done; return 1 }
mkdir -p $O
for v in ${=ONLY:-4.2 4.5 5.2 5.3}; do
  for try in $(seq 1 240); do
    while bg_blender; do sleep 5; done
    if [[ -x $GUARD ]]; then "$GUARD" 6 $BL[$v] -b --factory-startup --python $D/test_lite.py -- $O/$v > $O/$v.log 2>&1
    else $BL[$v] -b --factory-startup --python $D/test_lite.py -- $O/$v > $O/$v.log 2>&1; fi
    x=$?; [[ $x == 75 || $x == 137 ]] || break   # memory guard refused or killed: wait and retry
    sleep 60
  done
  grep -E "^ADDON|Traceback" $O/$v.log || echo "ADDON $v CRASH (see $O/$v.log)"
  grep "^CHECK.* FAIL" $O/$v.log
done
