# posEye 1.0.1

Patch to [1.0.0](RELEASE_NOTES_v1.0.0.md). Same features; three fixes. Unsigned, like 1.0.0.

## Fixed

- **A cut-off engine download could look finished.** The results archive was written straight to its final name. An interrupted transfer left a partial file that posEye then used. It is now written to a `.part` file, renamed only when complete, and removed on failure.
- **A coordinate written in exponent form was misread.** A value such as `1e308` in an SRT file was cut at the `e` and read as its prefix, which could place the drone at a wrong position with no error. Such values are now not read as coordinates.

## Source for FFmpeg (GPL)

posEye ships a GPLv3 build of FFmpeg 9.1 (see `THIRD_PARTY_NOTICES.md`). Corresponding source:

- FFmpeg 9.1 source archive: https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz, SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`, signature `ffmpeg-9.1.tar.xz.asc`.
- The binary is built by gyan.dev from source commit `74e4393595` (not yet verified against the archive; see the notice).
- Sources of the other linked libraries are being collected and are **not yet complete**. This is an open item and will be stated as such until it is finished.

## Testing

- The download test passes on this release's base.
- The new telemetry regression test fails without the fix and passes with it.
