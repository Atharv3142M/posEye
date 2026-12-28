# FFmpeg licence, source and the v1.0.0 gap

Checked 2026-12-28. Release-blocking for 1.1; the v1.0.0 gap is for Atharv to decide.

## What the shipped FFmpeg is

From the CI log of PR 76 (`ffmpeg -version`, `-buildconf`, `-L` on the shipped `ffmpeg.exe`):

- `ffmpeg version 9.1-essentials_build-www.gyan.dev`
- configured with `--enable-gpl --enable-version3`, so **GPLv3-or-later**, not LGPL.
- SHA-256 of `ffmpeg.exe`: `ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07` (pinned in CI).

## What the installer now carries (this PR)

`third_party/ffmpeg-notices/` is packaged as `resources\ffmpeg-notices\`:

- `README.txt`: exact build, SHA-256, licence, source offer, and the GPL-licensed libraries.
- `COPYING.GPLv3`: GPLv3 text (identical to `LICENSE.txt`).
- `ffmpeg-buildconf.txt`: written by the CI build from the shipped `ffmpeg.exe`.

CI step "Verify FFmpeg notices and source offer are packaged" fails the job if any of these is missing,
if the build configuration is not `--enable-gpl --enable-version3`, or if the notice does not name the pinned SHA-256.

## Source archive (verified 2026-12-28)

- Archive: `https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz`, SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`, 12,557,532 bytes.
- Signature: `https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.asc` verifies ("Good signature") against the FFmpeg release signing key `FCF986EA15E6E293A5644F10B4322F04D67658D8`, the fingerprint published on `https://ffmpeg.org/download.html`.
- The archive's own `RELEASE` file says `9.1`.
- `scripts/fetch-ffmpeg-source.ps1` checks the hash and the signature, and pins both. The desktop CI job runs it and uploads the archive and its signature as artifacts.

Binary check: the gyan.dev package `ffmpeg-9.1-essentials_build.zip` (SHA-256 `b9bbbb3a…d658fd`, matching its published `.sha256`) contains `bin/ffmpeg.exe` with SHA-256 `ED8F66CB…62BC07`, the pinned binary. Its own readme (`third_party/ffmpeg-notices/gyan-build-README.txt`) says the source is commit `74e4393595`.

Open: the commit `74e4393595` could not be checked against the tarball, because GitHub's FFmpeg repository is refused to this session (HTTP 403). The tarball is the signed 9.1 release, which the build names. Whether gyan.dev applies patches on top of it is not known from here.

## Libraries whose source counts

The build links these libraries (from `ffmpeg -buildconf`). The GPL-licensed ones need their source offered too:

- GPL: libx264, libx265, libxvid, libvidstab, librubberband, avisynth.
- Others, licence to confirm from each library's source: libaom, libass, libbzip2 (bzlib), libcairo, libcurl,
  libfontconfig, libfreetype, libfribidi, libgme, libgmp, libgnutls, libgsm, libharfbuzz, libiconv, libmp3lame,
  libopencore-amrnb, libopencore-amrwb, libopenjpeg, libopenmpt, libopus, libsdl2, libspeex, libsrt, libssh,
  libtheora, libvo-amrwbenc, libvorbis, libvpl, libvpx, libvmaf, libwebp, libxml2, libzimg, libzmq,
  libvapoursynth, openal, zlib, lzma, ffnvcodec, and the hardware interfaces (amf, cuda-llvm, cuvid,
  d3d11va, d3d12va, dxva2, nvdec, nvenc, vaapi).

Not verified here: each library's own licence text and whether its source is in the archive.

## v1.0.0: same gap, checked

- The v1.0.0 tag packages `ffmpeg.exe` (same 9.1.0 pin) and `THIRD_PARTY_NOTICES.md`.
- The v1.0.0 `THIRD_PARTY_NOTICES.md` names the exact build and the commit link. It does not include FFmpeg's
  licence text, the build configuration, or a source archive.
- The v1.0.0 release notes (GitHub release `v1.0.0`) do not link FFmpeg source or the licence.

Fix for v1.0.0 (not applied: it changes a published release, so Atharv decides). The archive and its hash are verified above. Add to the release notes:

> **FFmpeg (bundled `ffmpeg.exe`):** FFmpeg 9.1, gyan.dev essentials build
> (https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip), `ffmpeg.exe` SHA-256
> `ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07`. It is licensed under the GNU GPL
> version 3 or later. Its source: the FFmpeg 9.1 release source archive attached to this release
> (`ffmpeg-9.1.tar.xz`, SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`,
> signed by the FFmpeg release key), also at https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz. The posEye
> licence (GPLv3) is in LICENSE.txt in the installer.

And attach `ffmpeg-9.1.tar.xz` (and its `.asc`) to the `v1.0.0` release. Its hash is above and can be
checked against the official archive.

## Option: an LGPL build instead (analysis, not switched)

What the app uses from FFmpeg (checked in `apps/pipeline` and `apps/orchestrator`):

- Decoding the input video, with the filters `fps` and `scale` and `format`, into JPEG stills (`mjpeg`) and PNG samples (`png`), in `extract.py` and `capture_sample.py`.
- A stream-copy probe (`-c copy -f framecrc`) in `probe.py`. It doesn't encode.
- No encoder for H.264 or H.265 runs in the app. `libx264` appears only in `scripts/qualification/build_video.py`, a test-fixture generator that isn't shipped.

The GPL-only parts of this build are the encoders `libx264` and `libx265`, the filters from `libvidstab` and `librubberband`, `avisynth`, and `libxvid`. The app calls none of them.

The decoders and filters the app needs are native in this build and don't depend on GPL libraries: `h264`, `hevc`, `av1` (with `libaom_av1`), `prores`, `dnxhd`, `mjpeg`, `png`, and the `fps`, `scale` and `format` filters.

What an LGPL build would cost:
- **No ready-made LGPL package from gyan.dev.** Its essentials and full builds are all `--enable-gpl`. The LGPL build would have to be built from FFmpeg 9.1 source with `--disable-gpl`, in CI or elsewhere, and then pinned like the current binary. That build is new work.
- **LGPL linking rules.** The gyan build is static. A static LGPL build must also meet the LGPL relinking obligations, so it should be built as shared DLLs (ffmpeg.exe with its avcodec/avformat DLLs). Shipping the DLLs and their source offers is additional packaging.
- **Source still owed.** LGPL needs the source of FFmpeg and any LGPL library it links (for example libmp3lame, libgme), so the source-archive work is still needed, just for fewer libraries.
- **Input formats.** The decoders the app needs are native and should be unaffected. Confirm this on the real fixtures (the Path5 clip and the JB3D clip) before switching, because the app's input is other people's drone footage.

Recommendation: keep the GPL build for 1.1, because it is the one that's pinned and verified here. Switch to an LGPL build later only if it is built by CI, its binary is pinned, and it passes the real-footage check. Until then, the source archive and the library list in `third_party/ffmpeg-notices/` are the offer for the GPL build.

## Still missing

1. Confirming that commit `74e4393595` matches the 9.1 tarball, and that gyan.dev applies no patches. Needs GitHub's FFmpeg repository, which this session cannot reach.
2. Licence text and source for each library listed above. The versions are in `LIBRARY_VERSIONS.txt`, from the build's own readme; the licences still need confirming from each library's source.
3. An in-app licence view. The renderer has none; a Licences page belongs to the desktop UI work, so it is not added here.
4. The installer wrapper difference between two builds of one commit: CI logs the unpacked-file comparison (`sbom/repeat-build-diff.txt`), which showed no differing files. The NSIS wrapper is not compared yet.
