# posEye 1.0.1

Patch to [1.0.0](RELEASE_NOTES_v1.0.0.md). Same features, five fixes, and a different FFmpeg build that changes which videos open (see Changed). Unsigned, like 1.0.0.

## Fixed

- **A cut-off engine download could look finished.** The results archive was written straight to its final name. An interrupted transfer left a partial file that posEye then used. It is now written to a `.part` file, renamed only when complete, and removed on failure.
- **A coordinate written in exponent form was misread.** A value such as `1e308` in an SRT file was cut at the `e` and read as its prefix, which could place the drone at a wrong position with no error. Such values are now not read as coordinates.

## Extraction fixes

- **Extraction could stop partway through.** FFmpeg's error output went to a pipe that posEye only read after FFmpeg exited. If FFmpeg wrote more than a pipe buffer of messages, it blocked and the step never finished. FFmpeg's error output now goes to a temporary file, and its normal output is discarded. We have not measured how much error output a typical run produces.
- **Clearing an output folder removed everything in it.** Before extracting, and on cancel or failure, posEye deleted the whole output folder. It now deletes only its own `raw` and `frames` folders, and removes the output folder itself only if it is empty. In the app the output folder is always the job's own `extract` folder, so this mainly matters when the pipeline is run by hand with `dt-extract --out` on a folder that holds other files.
- **Existing photo metadata could be erased.** When a JPEG's existing EXIF block could not be read, the GPS tag was written over a blank EXIF block, which dropped the camera's metadata without a message. Such a file is now left unchanged and a warning is logged, so it gets no GPS tag. Files with no EXIF block are still tagged. Known gap: the extraction summary still counts such a frame as geotagged.

## Changed

- **FFmpeg is now a minimal LGPL build.** The installer ships `ffmpeg.exe` and `ffprobe.exe` built by posEye from the FFmpeg 9.1 source, under the GNU LGPL 2.1 or later. It replaces the gyan.dev GPLv3 build that 1.0.0 shipped. The build decodes only what posEye uses: H.264, HEVC, MJPEG, MPEG-4, MPEG-2, VP8, VP9, ProRes, DNxHD, FFV1, PNG and AAC/MP3 audio, in MP4/MOV, MKV/WebM, AVI and MPEG-TS containers.
- **AV1 files no longer open in 1.0.1.** 1.0.0 read AV1 video through the gyan build, so AV1 files opened there. The minimal build has no AV1 decoder, so they do not open in 1.0.1. posEye shows this message instead: "This video is AV1, which posEye cannot read yet. Convert it to H.264 or HEVC, for example with HandBrake, and try again." Convert the video and run it again.

## Source for FFmpeg (LGPL)

The shipped FFmpeg is the minimal LGPL 2.1-or-later build described above, with no GPL component (see `THIRD_PARTY_NOTICES.md`). Its licence text, build configuration and source offer are in `resources\ffmpeg-notices\` in the installer, and in `third_party/ffmpeg-notices/` in the repository. Corresponding source:

- FFmpeg 9.1 source archive: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz, SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`. Its signature is checked against the FFmpeg release key `FCF986EA15E6E293A5644F10B4322F04D67658D8` (`scripts/fetch-ffmpeg-source.ps1`).
- zlib 1.3.1 source (linked by the build): https://codeload.github.com/madler/zlib/tar.gz/refs/tags/v1.3.1, SHA-256 `17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c`.
- Build script and exact configure line: `scripts/build-ffmpeg-windows.sh` in the posEye repository.
- `ffmpeg.exe` SHA-256 for this build: `acc015ac336b2c37246b4be54eb1b61a0d97b01d4678d4834f9abf61290f7afd`; `ffprobe.exe`: `9502d48b36c946eab1d72685c7a10d2705ef9d40c8c3f692b78ce33495fa9601`. Both are from the CI build's `BUILD-INFO.txt` (CI run 52398599599).

Not verified:

- A second build of the same script gave the same `ffmpeg.exe` hash in CI (an earlier run whose build was cached). Byte-identical rebuilds are not otherwise checked.
- The binaries have not been run on a Windows PC outside CI.
- The AV1 message is checked by unit tests for detection and wording. It has not been seen in the installed app.
- posEye does not call `ffprobe.exe`. It is shipped because the build produces it.

## Testing

- Each fix has a test that fails on the 1.0.0 code and passes with the fix: the download test (`apps/orchestrator/tests/test_download_integrity.py`), the exponent-coordinate test (`apps/pipeline/tests/test_exponent_coordinates.py`), and the extraction tests (`apps/pipeline/tests/test_extract_hardening.py`).
- Pipeline and orchestrator tests on Windows in CI: 191 passed, 1 skipped.
- The installer is installed, run and uninstalled in CI, and the upgrade over the published 1.0.0 installer is checked in CI.
- Not tested: a clean Windows 11 machine, and the installed app opening an AV1 file.
