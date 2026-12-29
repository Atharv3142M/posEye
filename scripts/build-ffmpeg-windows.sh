#!/usr/bin/env bash
# Build a minimal ffmpeg.exe and ffprobe.exe for Windows x64 from the signature-checked FFmpeg 9.1 source,
# cross-compiled with mingw-w64 on Linux. Only what posEye calls is enabled; the only external library is zlib
# (needed by the PNG encoder). The result is LGPL-2.1-or-later, with no GPL components.
#
# Usage: scripts/build-ffmpeg-windows.sh <work-dir> <output-dir>
#   <work-dir>    scratch space for the build
#   <output-dir>  receives ffmpeg.exe, ffprobe.exe, BUILD-INFO.txt and the source archive it was built from
#
# Inputs (pinned here): FFmpeg 9.1 archive and signature (scripts/fetch-ffmpeg-source.ps1 checks the same
# values on Windows), zlib 1.3.1 from its tag. Every download is checked against its SHA-256 before use.
set -euo pipefail
# Fixed timestamps: the PE link time and any __DATE__ use this epoch.
export SOURCE_DATE_EPOCH=1767225600

work="${1:?usage: build-ffmpeg-windows.sh <work-dir> <output-dir>}"
out="${2:?usage: build-ffmpeg-windows.sh <work-dir> <output-dir>}"

FFMPEG_URL="https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz"
FFMPEG_SHA256="1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433"
ZLIB_URL="https://codeload.github.com/madler/zlib/tar.gz/refs/tags/v1.3.1"
ZLIB_SHA256="17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c"
CROSS="x86_64-w64-mingw32-"

command -v "${CROSS}gcc" >/dev/null || { echo "Install mingw-w64 (${CROSS}gcc)." >&2; exit 1; }

mkdir -p "$work" "$out"
work=$(cd "$work" && pwd)
# Map the work folder to a fixed path in compiled output (kept out of the configure line).
export CFLAGS="-ffile-prefix-map=$work=/build -fdebug-prefix-map=$work=/build"
out=$(cd "$out" && pwd)

fetch() { # url sha256 dest
  curl -fsSL --retry 4 --retry-delay 5 -o "$3" "$1"
  local actual
  actual=$(sha256sum "$3" | cut -d' ' -f1)
  if [ "$actual" != "$2" ]; then echo "SHA-256 of $3 is $actual, expected $2" >&2; exit 1; fi
}

# 1. zlib, built static for mingw.
fetch "$ZLIB_URL" "$ZLIB_SHA256" "$work/zlib-1.3.1.tar.gz"
rm -rf "$work/zlib" && mkdir "$work/zlib"
tar -xzf "$work/zlib-1.3.1.tar.gz" -C "$work/zlib" --strip-components=1
make -C "$work/zlib" -f win32/Makefile.gcc PREFIX="$CROSS" libz.a

# 2. FFmpeg 9.1, configured for this posEye build only.
fetch "$FFMPEG_URL" "$FFMPEG_SHA256" "$work/ffmpeg-9.1.tar.xz"
rm -rf "$work/src" && mkdir "$work/src"
tar -xJf "$work/ffmpeg-9.1.tar.xz" -C "$work/src" --strip-components=1
cd "$work/src"

CONFIGURE_ARGS=(
  --enable-cross-compile
  --target-os=mingw32
  --arch=x86_64
  --cross-prefix="$CROSS"
  --prefix=/build/install
  --disable-everything
  --disable-programs
  --enable-ffmpeg
  --enable-ffprobe
  --disable-doc
  --disable-network
  --disable-autodetect
  --disable-debug
  --disable-ffplay
  --disable-w32threads
  --enable-zlib
  "--extra-cflags=-I../zlib"
  "--extra-ldflags=-L../zlib -Wl,--no-insert-timestamp"
  --enable-decoder=h264,hevc,mjpeg,mpeg4,mpeg2video,vp8,vp9,prores,dnxhd,ffv1,png,aac,mp3,pcm_s16le
  --enable-demuxer=mov,matroska,avi,mpegts
  --enable-muxer=image2,image2pipe,framecrc,null
  --enable-encoder=mjpeg,png
  --enable-parser=h264,hevc,mjpeg,mpeg4video,mpegvideo,vp8,vp9,aac
  --enable-protocol=file,pipe
  --enable-filter=fps,scale,null,format
)
./configure "${CONFIGURE_ARGS[@]}" > "$work/configure.log" 2>&1 || { tail -30 "$work/configure.log" >&2; exit 1; }
make -j"$(nproc)" > "$work/make.log" 2>&1
make install DESTDIR="$work/root" > "$work/install.log" 2>&1

cp "$work/root/build/install/bin/ffmpeg.exe" "$work/root/build/install/bin/ffprobe.exe" "$out/"

# 3. Record exactly what was built, so the build can be repeated and the notices can name it.
{
  echo "posEye minimal FFmpeg build (Windows x64, cross-compiled with mingw-w64)"
  echo "FFmpeg: 9.1, $FFMPEG_URL, SHA-256 $FFMPEG_SHA256"
  echo "zlib: 1.3.1, $ZLIB_URL, SHA-256 $ZLIB_SHA256"
  echo "Toolchain: $("${CROSS}gcc" --version | head -1)"
  echo "Assembler: $(nasm -v | head -1)"
  echo "Configure:"
  printf '  %s\n' "${CONFIGURE_ARGS[@]}"
  echo "$(grep -m1 "License:" "$work/configure.log" | sed "s/^ *//")"
  echo "ffmpeg.exe SHA-256: $(sha256sum "$out/ffmpeg.exe" | cut -d' ' -f1)"
  echo "ffprobe.exe SHA-256: $(sha256sum "$out/ffprobe.exe" | cut -d' ' -f1)"
} > "$out/BUILD-INFO.txt"
cp "$work/ffmpeg-9.1.tar.xz" "$out/"
cat "$out/BUILD-INFO.txt"
