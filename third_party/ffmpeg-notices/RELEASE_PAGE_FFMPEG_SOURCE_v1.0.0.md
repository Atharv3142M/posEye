## FFmpeg source

posEye 1.0.0 ships `ffmpeg.exe` from the gyan.dev FFmpeg 9.1 essentials build (SHA-256 `ed8f66cb877087a96f5bbb40a2944f0e764f2ad8870d5cb647360d912e62bc07`). That build is GPLv3. Its configuration and library list are in the builder's README, in the [.7z package](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.7z) (SHA-256 `835b9a733445ba7a56a37a26cf7bde84e2f3ce7da2a8ec984276bb2abb1b922c`).

- FFmpeg 9.1 source archive: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz (SHA-256 `1a4d394ae63d190a526cd052eb4415c156b5c5e2df37efab41a7de0b8fde2433`). The GPG signature has not been checked.
- The builder's README names the source as FFmpeg commit 74e4393595. That is the builder's statement and has not been checked.
- Linked libraries: all 47 are listed in [LIBRARY_SOURCES.tsv](https://github.com/Atharv3142M/posEye/blob/main/third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv), with each version's basis, source link and SHA-256. 40 versions come from the builder's README or the binary itself. 6 are inferred from MSYS2 package dates (bzip2, gmp, libiconv, libxml2, xz, fontconfig). 1 is unknown (libmfx). 6 sources could not be reached (x265, aom, cairo, gsm, lame, libmfx).

posEye 1.0.1 ships a corrected LGPL build of FFmpeg 9.1 instead. See its [release notes](https://github.com/Atharv3142M/posEye/releases/tag/v1.0.1).
