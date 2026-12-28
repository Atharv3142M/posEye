#!/usr/bin/env bash
# Fetch the source of every library linked into the shipped FFmpeg build, check each archive
# against the SHA-256 pinned in third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv, and bundle them
# with the FFmpeg 9.1 source archive as one file per release.
#
# Usage: scripts/fetch-library-sources.sh <release-dir>
#   <release-dir> must already hold ffmpeg-9.1.tar.xz and its .asc (scripts/fetch-ffmpeg-source.ps1).
#
# Output, in <release-dir>:
#   library-sources/<name>.tar.gz     one archive per obtainable library
#   library-sources/SHA256SUMS        hashes of those archives
#   library-sources/LIBRARY_SOURCES.tsv  the manifest used
#   library-sources/NOT_OBTAINED.txt  libraries whose exact source could not be fetched
#   posEye-ffmpeg-9.1-sources.tar     the bundle: FFmpeg archive + library sources + the lists above
#   posEye-ffmpeg-9.1-sources.tar.sha256
#
# A fetched archive whose SHA-256 differs from the pin fails the script. Refresh a pin only after
# reviewing what changed upstream, and update LIBRARY_SOURCES.tsv in the same change.
set -euo pipefail

here=$(cd "$(dirname "$0")/.." && pwd)
# LIBRARY_MANIFEST may point at another manifest (used to test the script offline); CI leaves it unset.
manifest="${LIBRARY_MANIFEST:-$here/third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv}"
out="${1:?usage: fetch-library-sources.sh <release-dir>}"
ffmpeg="$out/ffmpeg-9.1.tar.xz"
src="$out/library-sources"

[ -f "$ffmpeg" ] || { echo "Missing $ffmpeg; run scripts/fetch-ffmpeg-source.ps1 first." >&2; exit 1; }
[ -f "$ffmpeg.asc" ] || { echo "Missing $ffmpeg.asc" >&2; exit 1; }

rm -rf "$src"
mkdir -p "$src"
notobtained="$src/NOT_OBTAINED.txt"
: > "$src/PROBE.txt"
: > "$notobtained"

obtained=0
missing=0
echo "Library source fetch (manifest order: GPL-linked libraries first)"
printf '%-16s %-4s %-44s %s\n' name gpl version result
while IFS=$'\t' read -r name gpl version status url sha note; do
  case "$status" in
    obtained)
      [ -n "$sha" ] || { echo "$name: no SHA-256 pinned in the manifest" >&2; exit 1; }
      file="$src/$name.tar.gz"
      curl -fsSL --retry 4 --retry-delay 5 -m 900 -o "$file" "$url" \
        || { echo "$name: download failed from $url" >&2; exit 1; }
      actual=$(sha256sum "$file" | cut -d' ' -f1)
      if [ "$actual" != "$sha" ]; then
        echo "$name: SHA-256 $actual does not match the pinned $sha" >&2
        exit 1
      fi
      printf '%-16s %-4s %-44s %s\n' "$name" "$gpl" "$version" "verified $actual"
      obtained=$((obtained + 1))
      ;;
    probe)
      # Official URL with no pin yet: download and record the hash for review, never fail the run.
      # A probed archive is not bundled until its hash and version are pinned in the manifest.
      probe_file="$src/$name.probe"
      if curl -fsSL --retry 2 -m 900 -o "$probe_file" "$url"; then
        printf '%s\t%s\t%s\t%s\n' "$name" "$version" "$(sha256sum "$probe_file" | cut -d' ' -f1)" "$url" >> "$src/PROBE.txt"
        printf '%-16s %-4s %-44s %s\n' "$name" "$gpl" "$version" "probed (not pinned, not bundled)"
      else
        printf '%s\t%s\t%s\n' "$name" "$version" "$url" >> "$src/PROBE.txt"
        printf '%-16s %-4s %-44s %s\n' "$name" "$gpl" "$version" "probe failed (not pinned)"
      fi
      rm -f "$probe_file"
      printf '%s\t%s\t%s\n' "$name" "$version" "$note" >> "$notobtained"
      missing=$((missing + 1))
      ;;
    not-obtained)
      printf '%s\t%s\t%s\n' "$name" "$version" "$note" >> "$notobtained"
      printf '%-16s %-4s %-44s %s\n' "$name" "$gpl" "$version" "NOT OBTAINED"
      missing=$((missing + 1))
      ;;
    *)
      echo "$name: unknown status '$status' in the manifest" >&2
      exit 1
      ;;
  esac
done < <(tail -n +2 "$manifest")

cp "$manifest" "$src/LIBRARY_SOURCES.tsv"
(cd "$src" && sha256sum ./*.tar.gz | sed 's#\./##' > SHA256SUMS)

bundle="$out/posEye-ffmpeg-9.1-sources.tar"
rm -f "$bundle"
tar -cf "$bundle" -C "$out" ffmpeg-9.1.tar.xz ffmpeg-9.1.tar.xz.asc library-sources
(cd "$out" && sha256sum "$(basename "$bundle")" > "$(basename "$bundle").sha256")

echo
echo "Verified $obtained library source archives; $missing not obtained (see library-sources/NOT_OBTAINED.txt)."
echo "Bundle: $bundle"
cat "$bundle.sha256"
