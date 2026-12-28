#!/usr/bin/env bash
# Path5, first 14 s at 2 fps (28 frames): default and gps-accuracy 1, four repeats each (alternating).
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
data="${1:-/home/user/realdata/path5/geotagged}"
root="${2:-/home/user/realdata/runs-path5}"
mkdir -p "$root"
for rep in r1 r2 r3 r4; do
  for setting in default gps1; do
    name="path5-$setting-$rep"
    extra=()
    [ "$setting" = gps1 ] && extra=(--gps-accuracy 1)
    "$here/run_engine.sh" "$data" "$root/$name" "${extra[@]}" > "$root/$name.log" 2>&1
    echo "$name done $(date +%H:%M:%S) $(cat "$root/$name/status.txt" 2>/dev/null)" >> "$root/matrix.log"
  done
done
echo "path5 finished $(date +%H:%M:%S)" >> "$root/matrix.log"
