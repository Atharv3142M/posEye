FFmpeg in posEye: licence, exact build and source (minimal build)
=================================================================

Status: NOT YET SHIPPED. The 1.0.1 installer still bundles the gyan.dev GPLv3 build, described in
THIRD_PARTY_NOTICES.md. This folder describes the minimal LGPL build; it applies once that build is
switched in, after the FFmpeg comparison passes.

This folder is packaged in the installer as resources\ffmpeg-notices\.

Component    ffmpeg.exe (resources\ffmpeg.exe). ffprobe.exe is built but not shipped: posEye runs only ffmpeg.
Version      FFmpeg 9.1
Build        Built by posEye from the FFmpeg 9.1 source archive, with the script
             scripts/build-ffmpeg-windows.sh in the posEye repository. The script fixes the
             source, zlib, toolchain and configure line, and writes BUILD-INFO.txt with the
             SHA-256 of every file it produces.
Target       Windows x64 (mingw-w64 cross-compiler, Ubuntu build host)
Licence      GNU Lesser General Public License, version 2.1 or later, for FFmpeg.
             The build contains no GPL-licensed component: it is configured with
             --disable-everything, and no GPL library is linked. zlib is linked, under the
             zlib licence, which is in ZLIB-LICENCE.txt in this folder.
             The full LGPL 2.1 text is LGPL-2.1.txt in this folder, copied from the FFmpeg 9.1 source.
Configuration  BUILD-INFO.txt, written by the build script, with the exact configure line.
Installed    ffmpeg-binary.txt in this folder names the SHA-256 of the ffmpeg.exe in this installer.

Source
------
FFmpeg 9.1 source archive: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
  SHA-256 1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433
  Signature verified against key FCF986EA15E6E293A5644F10B4322F04D67658D8.
zlib 1.3.1 source: https://codeload.github.com/madler/zlib/tar.gz/refs/tags/v1.3.1
  SHA-256 17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c
The build script, scripts/build-ffmpeg-windows.sh, is in the posEye repository, with its exact
configure line. Rebuilding with it gives the same two source archives and the configure line above.

Enabled components (from the configure line)
--------------------------------------------
Decoders: h264, hevc (8 and 10 bit), mjpeg, mpeg4, mpeg2video, vp8, vp9, prores, dnxhd,
          png, aac, mp3, pcm_s16le
Demuxers: mov (MP4, MOV, M4V, 3GP), matroska (MKV, WebM), avi, mpegts (MTS)
Muxers:   image2, image2pipe, framecrc, null
Encoders: mjpeg, png
Filters:  fps, scale, null, format
Protocols: file, pipe

Not included
------------
AV1 decoding. FFmpeg has no native software AV1 decoder; it needs an external library
(libdav1d or libaom), which this build does not link. Files that carry only AV1 will not decode
in this build. What the app shows for them is not yet checked.

Not verified
------------
The build is reproducible: two local builds in different folders were byte-identical. Its CI
hash is recorded in BUILD-INFO.txt. The build has not been run on a Windows PC outside CI. The comparison runs in CI against the
gyan 9.1 binary, byte for byte, on the extracted frames.
