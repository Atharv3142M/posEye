#!/usr/bin/env bash
# Phantom 4 RTK, first 60 s: default and gps-accuracy 1, two repeats each (alternating).
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
data="${1:-/home/user/realdata/p4rtk/geotagged}"
root="${2:-/home/user/realdata/runs}"
for rep in r1 r2; do
  for setting in default gps1; do
    name="p4rtk-$setting-$rep"
    extra=()
    [ "$setting" = gps1 ] && extra=(--gps-accuracy 1)
    "$here/run_engine.sh" "$data" "$root/$name" "${extra[@]}" > "$root/$name.out" 2>&1
    echo "$name done $(date +%H:%M:%S) $(cat $root/$name/status.txt 2>/dev/null)" >> "$root/matrix.log"
  done
done
echo "p4rtk finished $(date +%H:%M:%S)" >> "$root/matrix.log"
