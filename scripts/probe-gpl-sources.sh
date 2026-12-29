#!/usr/bin/env bash
# Report-only probe for the GPL-linked libraries the source bundle cannot pin yet: x264 0.165.3223,
# x265 4.3-107-g0aa41217 and xvidcore 1.3.7-5. Prints the SHA-256 of each archive and checks it against
# the version string, so that a reviewed follow-up can pin them. Never fails the job.
#
# Usage: scripts/probe-gpl-sources.sh <output-dir>
set -u
out="${1:?usage: probe-gpl-sources.sh <output-dir>}"
mkdir -p "$out"
report="$out/GPL_PROBE.txt"
: > "$report"
say() { echo "$*" | tee -a "$report"; }

# xvidcore 1.3.7: the release tarball from the project's download host.
xv="$out/xvidcore-1.3.7.tar.gz"
xvurl="https://downloads.xvid.com/downloads/xvidcore-1.3.7.tar.gz"
if curl -fsSL --retry 2 -m 600 -o "$xv" "$xvurl"; then
  say "xvidcore 1.3.7 url=$xvurl sha256=$(sha256sum "$xv" | cut -d' ' -f1) bytes=$(stat -c %s "$xv") top=$(tar -tzf "$xv" | head -1)"
else
  say "xvidcore 1.3.7 probe failed: $xvurl"
fi

# x264: the build number and commit count must both match 0.165.3223 (X264_BUILD 165, 3223 commits).
if git clone -q --bare https://code.videolan.org/videolan/x264 "$out/x264.git" 2>/dev/null; then
  build_expected=165; count_expected=3223
  sha=$(git -C "$out/x264.git" rev-list --first-parent --reverse master 2>/dev/null | sed -n "${count_expected}p")
  if [ -n "$sha" ]; then
    build=$(git -C "$out/x264.git" show "$sha:x264.h" 2>/dev/null | sed -n 's/.*define X264_BUILD \([0-9]*\).*/\1/p' | head -1)
    cnt=$(git -C "$out/x264.git" rev-list --count "$sha")
    say "x264 commit #${count_expected} on master: $sha X264_BUILD=$build rev-list-count=$cnt (expected build $build_expected, count $count_expected)"
    if [ "$build" = "$build_expected" ] && [ "$cnt" = "$count_expected" ]; then
      say "x264 match: 0.${build}.${cnt} at $sha"
      xa="$out/x264-$sha.tar.gz"
      xaurl="https://code.videolan.org/videolan/x264/-/archive/$sha/x264-$sha.tar.gz"
      if curl -fsSL --retry 2 -m 600 -o "$xa" "$xaurl"; then
        say "x264 0.165.3223 url=$xaurl commit=$sha sha256=$(sha256sum "$xa" | cut -d' ' -f1) bytes=$(stat -c %s "$xa")"
      else
        say "x264 archive probe failed: $xaurl"
      fi
    else
      say "x264 no match at this commit"
    fi
  else
    say "x264 history shorter than $count_expected commits"
  fi
else
  say "x264 clone failed: https://code.videolan.org/videolan/x264"
fi

# x265: the commit 0aa41217 must be present and describe as 4.3-107-g0aa41217.
if git clone -q --bare https://code.videolan.org/videolan/x265 "$out/x265.git" 2> "$out/x265-clone.err"; then
  desc=$(git -C "$out/x265.git" describe --tags --long 0aa41217 2>/dev/null || echo "not present")
  say "x265 0aa41217 describe: $desc (expected 4.3-107-g0aa41217)"
  if [ "$desc" = "4.3-107-g0aa41217" ]; then
    arc="$out/x265-0aa41217.tar.gz"
    url="https://code.videolan.org/videolan/x265/-/archive/0aa41217/x265-0aa41217.tar.gz"
    if curl -fsSL --retry 2 -m 600 -o "$arc" "$url"; then
      say "x265 4.3-107-g0aa41217 url=$url sha256=$(sha256sum "$arc" | cut -d' ' -f1) bytes=$(stat -c %s "$arc")"
    else
      say "x265 archive probe failed: $url"
    fi
  fi
else
  say "x265 clone failed: https://code.videolan.org/videolan/x265: $(tail -2 "$out/x265-clone.err" | tr '\n' ' ')"
fi

rm -rf "$out/x264.git" "$out/x265.git" "$out/x265-clone.err"
echo "Report: $report"
exit 0
