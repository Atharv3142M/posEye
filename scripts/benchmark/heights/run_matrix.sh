#!/usr/bin/env bash
# Synthetic matrix: each run is engine + truth score. Results land in <root>/runs/<name>/score.json.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="${1:-/home/user/synthetic}"
for gps in gps0 gps15; do
  for terrain in mixed flat; do
    for setting in default gps1; do
      for rep in r1 r2; do
        name="$terrain-$gps-$setting-$rep"
        data="$root/$terrain-$gps-s1"
        extra=()
        [ "$setting" = gps1 ] && extra=(--gps-accuracy 1)
        "$here/run_engine.sh" "$data" "$root/runs/$name" "${extra[@]}" > "$root/runs/$name.out" 2>&1
        python3 "$here/synthetic_flights.py" score "$data" "$root/runs/$name/odm/code/opensfm/reconstruction.json" "$root/runs/$name/odm/code/opensfm/reconstruction.topocentric.json" \
          --out-json "$root/runs/$name/score.json" >> "$root/runs/$name.out" 2>&1 || echo "score failed" >> "$root/runs/$name.out"
        echo "$name done $(date +%H:%M:%S)" >> "$root/matrix.log"
      done
    done
  done
done
echo "matrix finished $(date +%H:%M:%S)" >> "$root/matrix.log"
