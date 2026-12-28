FFmpeg in posEye: licence, exact build and source (minimal build)
=================================================================

This folder is packaged in the installer as resources\ffmpeg-notices\.

Component    ffmpeg.exe and ffprobe.exe (resources\ffmpeg.exe, resources\ffprobe.exe). posEye runs
             ffmpeg.exe. ffprobe.exe is built from the same source and shipped beside it.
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
Configuration  ffmpeg-buildconf.txt in this folder: the output of ffmpeg -version, -buildconf and -L
             from the binary in this installer, written by the CI build. The configure line is also
             in BUILD-INFO.txt, written by the build script.
Installed    ffmpeg-binary.txt in this folder names the SHA-256 of the ffmpeg.exe in this installer.

Source
------
FFmpeg 9.1 source archive: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz
  SHA-256 1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433
  Signature verified against key FCF986EA15E6E293A5644F10B4322F04D67658D8
  (scripts/fetch-ffmpeg-source.ps1 checks the SHA-256 and the signature).
zlib 1.3.1 source: https://codeload.github.com/madler/zlib/tar.gz/refs/tags/v1.3.1
  SHA-256 17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c
The build script, scripts/build-ffmpeg-windows.sh, is in the posEye repository, with its exact
configure line. It checks both archives against these SHA-256 values before it uses them.

Enabled components (from the configure line in scripts/build-ffmpeg-windows.sh)
--------------------------------------------
Decoders:  h264, hevc, mjpeg, mpeg4, mpeg2video, vp8, vp9, prores, dnxhd, ffv1, png, aac, mp3,
           pcm_s16le
Demuxers:  mov (MP4, MOV, M4V, 3GP), matroska (MKV, WebM), avi, mpegts (MTS)
Muxers:    image2, image2pipe, framecrc, null
Encoders:  mjpeg, png
Filters:   fps, scale, null, format
Protocols: file, pipe
Parsers:   h264, hevc, mjpeg, mpeg4video, mpegvideo, vp8, vp9, aac

Not included
------------
AV1 decoding. This build links no software AV1 decoder (no libdav1d or libaom), and FFmpeg's
native AV1 decoder is not enabled. Files that carry only AV1 do not decode in this build. posEye
shows a message for them ("This video is AV1, which posEye cannot read yet. Convert it to H.264
or HEVC ...") and does not try to extract them.

Not verified
------------
Only what the CI run on the release branch records is verified. Anything else is listed here as
not verified:
- The build is not repeated in CI, so reproducibility (identical bytes from a second build) is
  not shown by CI.
- The shipped binaries have not been run on a Windows PC outside CI.
- The FFmpeg comparison (scripts/compare-ffmpeg.sh, .github/workflows/ffmpeg-compare.yml) checks this
  build against the gyan 9.1 binary on frames. It passed in CI on this branch (job "compare", run 52398599562). It
  checks outputs on test footage and synthetic clips, not every file type posEye accepts.
- The AV1 message is covered by unit tests for detection and wording. It has not been seen in the
  installed app.
