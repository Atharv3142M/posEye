#!/usr/bin/env bash
# Compare the shipped FFmpeg binary with the minimal build on the same inputs.
# Usage: compare-ffmpeg.sh <reference ffmpeg.exe> <candidate ffmpeg.exe> <clip>...
# Every extracted frame and every decoded frame must be byte-identical.
# Exits non-zero on any difference, and writes a report under $OUT (default ./ffcompare).
set -euo pipefail

REF="$1"; CAND="$2"; shift 2
OUT="${OUT:-ffcompare}"
mkdir -p "$OUT"
REPORT="$OUT/report.txt"
: > "$REPORT"
fail=0

for clip in "$@"; do
  name="$(basename "$clip")"
  name="${name%.*}"
  for which in ref cand; do
    bin=$([ "$which" = ref ] && echo "$REF" || echo "$CAND")
    d="$OUT/$name.$which"
    rm -rf "$d"; mkdir -p "$d/jpg"
    # Extraction, the same filter and quality posEye uses.
    "$bin" -hide_banner -loglevel error -y -i "$clip" -vf fps=3:round=up -qscale:v 2 "$d/jpg/f_%03d.jpg"
    # Decoded frames, before any conversion.
    "$bin" -hide_banner -loglevel error -i "$clip" -map 0:v:0 -f framemd5 "$d/decoded.framemd5"
    # Speed: decode the whole clip with no output.
    start=$(date +%s.%N)
    "$bin" -hide_banner -loglevel error -i "$clip" -map 0:v:0 -f null -
    end=$(date +%s.%N)
    echo "$name $which decode_seconds=$(python -c "print(round($end-$start,2))")" >> "$REPORT"
  done

  if diff -r "$OUT/$name.ref/jpg" "$OUT/$name.cand/jpg" > /dev/null \
     && cmp -s "$OUT/$name.ref/decoded.framemd5" "$OUT/$name.cand/decoded.framemd5"; then
    echo "$name: identical ($(ls "$OUT/$name.ref/jpg" | wc -l) frames, decoded frames match)" | tee -a "$REPORT"
  else
    echo "$name: DIFFERENT" | tee -a "$REPORT"
    fail=1
  fi
done

cat "$REPORT"
exit $fail
