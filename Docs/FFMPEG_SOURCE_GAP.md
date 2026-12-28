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

## Source archive

`scripts/fetch-ffmpeg-source.ps1` downloads the FFmpeg 9.1 source archive and checks its SHA-256. It needs
`FFMPEG_SOURCE_URL` and `FFMPEG_SOURCE_SHA256`, taken from the official FFmpeg release. **Neither is known
yet.** This environment cannot reach ffmpeg.org or gyan.dev, so the URL and hash can't be confirmed here.
The GitHub-hosted runner probably can reach them, but the values must still be checked against the
official release before they are pinned.

Until the archive is attached, the release is not compliant with the GPL source requirement for FFmpeg.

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

Fix for v1.0.0 (not applied: it changes a published release, so Atharv decides). Add to the release notes:

> **FFmpeg (bundled `ffmpeg.exe`):** FFmpeg 9.1, gyan.dev essentials build, SHA-256
> `ED8F66CB877087A96F5BBB40A2944F0E764F2AD8870D5CB647360D912E62BC07`. It is licensed under the GNU GPL
> version 3 or later. Source: https://github.com/FFmpeg/FFmpeg/commit/74e4393595 and the FFmpeg 9.1 source
> archive attached to this release, with SHA-256 `<to be set from the official release>`. The posEye
> licence (GPLv3) is in LICENSE.txt in the installer.

And attach the FFmpeg 9.1 source archive to the `v1.0.0` release, with the hash above. Both need the
official archive's URL and hash first.

## Still missing

1. The official FFmpeg 9.1 source archive URL and SHA-256 (needs a reachable source, or Atharv's copy).
2. Licence text and source for each library listed above, confirmed from their sources.
3. An in-app licence view. The renderer has none; a Licences page belongs to the desktop UI work, so it is not added here.
4. Unpacking the two CI installers to find what differs: the run artifacts download from a blob host this session cannot reach.
