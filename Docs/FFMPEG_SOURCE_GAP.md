# FFmpeg licence, source and the v1.0.0 gap

**Status for 1.1.0 (checked 2026-12-31 on main):** the installer ships the minimal LGPL 2.1 build from `scripts/build-ffmpeg-windows.sh`, not the gyan.dev GPL build. The x265 gap below applies to the GPL build, used by v1.0.0 and earlier, and to `LIBRARY_SOURCES.tsv`. It does not apply to 1.1.0.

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

## Library sources: fetched, hashed and bundled

`third_party/ffmpeg-notices/LIBRARY_SOURCES.tsv` lists every linked library with the version from the build,
the exact source fetched (a commit or a release tarball), and its SHA-256. `scripts/fetch-library-sources.sh`
downloads each archive, fails if any hash differs from its pin, and bundles the result with the FFmpeg 9.1
archive and signature as one file: `posEye-ffmpeg-9.1-sources.tar`, with a `.sha256` next to it. CI runs the
script after the FFmpeg fetch, and uploads the bundle with the installer.

Checked on 2026-12-28 (GPL-linked libraries are listed first in the manifest):

- **Obtained, 32 archives**, each at the exact commit, tag or release tarball: vidstab, rubberband, avisynth+ and
  x264 (GPL); xvidcore (GPL, release tarball 1.3.7); amf-headers, curl, ffnvcodec, freetype, fribidi, game-music-emu,
  harfbuzz, libass, libssh, libvpl, libwebp, openal-soft, opencore-amr, openjpeg, openmpt, opus, SDL, speex, srt,
  theora, vaapi, vapoursynth, vmaf, vorbis, vpx, zeromq, zimg. Each commit's `git describe` (or, for snapshots, its
  count from the tag) reproduces the build's version string. x264 is checked by CI: commit 0480cb05 is the 3223rd
  commit on master and its `X264_BUILD` is 165. xvidcore 1.3.7 is the upstream release; the `-5` is a packaging suffix.
  Some differ only in the abbreviation length or in a packaging suffix (`-1`, `-2`, `-5`).
- **Not obtained, 14 libraries**, listed in the bundle as `library-sources/NOT_OBTAINED.txt`:
  - GPL: **x265 4.3-107-g0aa41217**. Commit 0aa41217 is not in any public x265 repository reachable from CI (the
    videolan mirror and the Bitbucket repository top out at tag 4.2, and code.videolan.org has no public x265
    repository). It needs the 4.3 snapshot from the project.
  - Others: aom (its host is refused here), cairo (refused here), gsm, lame 4.0 (only 3.100 is reachable, not this
    build), libvo-amrwbenc snapshot (only v0.1.3 is reachable), and bzip2, fontconfig, gmp, gnutls, iconv, libxml2,
    zlib, lzma (their versions are not in `LIBRARY_VERSIONS.txt`).
- **Size:** the bundle is about 806 MB, mostly the AMF archive (625 MB: the whole AMF repository, of which only the
  headers are compiled in). It is one file, but it is large.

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

1. **GPL source for x265 4.3-107-g0aa41217.** Not in any public repository reachable from CI (see above). Until it is
   bundled, the bundle does not fully meet the GPL source offer for this build. Fix: the 4.3 source from the project,
   pinned in `LIBRARY_SOURCES.tsv`.
2. Confirming that commit `74e4393595` matches the 9.1 tarball, and that gyan.dev applies no patches. Needs GitHub's
   FFmpeg repository, which this session cannot reach.
3. The other 13 libraries listed as not obtained (`library-sources/NOT_OBTAINED.txt` in the bundle), and the licence text
   of each library. The versions are in `LIBRARY_VERSIONS.txt`; the licences still need confirming from each source.
4. An in-app licence view. In progress on its own branch (`claude/licences-view`).
5. Build provenance attestation (not pinned: the action's commit could not be verified from this session).
6. The installer wrapper difference between two builds of one commit: CI logs the unpacked-file comparison
   (`sbom/repeat-build-diff.txt`), which showed no differing files. The NSIS wrapper is not compared yet.
