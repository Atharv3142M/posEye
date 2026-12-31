# posEye 1.1.0

> **Unsigned installer.** This release's Windows installer is not code-signed. Windows SmartScreen may warn, and Smart App Control, where it is on, may block it. Smart App Control has no per-app exception that posEye can add. Check the SHA-256 below before you run it.
>
> **Not tested:** a clean Windows 11 install, and engine setup on Windows 11 with Docker Desktop installed. Variable frame-rate and older Autel recordings have not been tested on real flights. SmartScreen and Smart App Control behaviour was not tested.

The previous stable download is [v1.0.1](https://github.com/Atharv3142M/posEye/releases/tag/v1.0.1). Projects saved by this release gain new records, and older versions do not read those records. Copy your projects before you upgrade.

posEye turns drone video and telemetry into georeferenced 3D models and GIS outputs, on your own PC. This release adds an offline 2D map, heights, measurements, an accuracy check against independent points, resume, a project record and a comparison of repeat runs.

## Added

- **Offline 2D map.** A finished project with a position on Earth is shown as a flat map with the orthophoto, the flight path and the frames, in the project's own coordinate system. Click a frame to compare its GPS position with where the engine placed the camera.
- **Heights on the map.** Surface (DSM) and ground (DTM) models, slope, contour lines and elevation profiles, which can be saved as CSV. Each height layer says what it is measured from.
- **Notes, lines and areas on the map**, with lengths and areas flat and along the surface or ground. Export as GeoPackage, GeoJSON or CSV.
- **Accuracy check with independent points (experimental).** Mark surveyed points as checkpoints. posEye keeps them from the engine and reports the error at each one, east, north, height and in total.
- **Resume.** An interrupted, failed or cancelled project continues from its last finished step after posEye checks that its files are unchanged. It never restarts from the video by itself.
- **Project record.** Each project keeps `project_manifest.json`: input hashes, video timing, telemetry coverage, why each frame was kept or dropped, settings, engine version and options, and hashes of exported files. It holds no coordinates or folder paths.
- **Run again and compare** a finished project from the same files and settings.
- **Flight check before processing** from measured flight numbers, with warnings for heights above take-off, rounded coordinates and a telemetry file that does not match the video.
- **Warning when solved camera heights disagree with GPS, and a retry.** The engine sometimes bends the camera path, which can shift heights by metres (see Known issues). When a finished project's camera heights warn, posEye offers to run it again with the engine's GPS accuracy set to 1 m. The retry is a new linked project; the original is kept, and the retry's record holds both height checks. The default engine setting is unchanged. In one Path5 test the spread fell from 1.85 m to 0.11 m, and in a 20-second Fast rehearsal from 1.19 m to 0.10 m. Agreement with GPS does not prove the model is accurate.
- **Point cloud in the viewer**, streamed as a COPC octree, with height-band clipping, camera views and box selection.
- **Comparison of two flights over one site** (provisional): heights are compared on ground that looks unchanged, and a change map shows where they differ. Volumes are withheld where too much of the ground is rough or next to a gap, or where heights or the camera path disagree. See Known issues.
- **Redacted project record bundle** and an offline check of exported files in a project folder.
- **Point lists** can be imported into the frame tagger, and marks are saved with the project.
- **Telemetry formats.** Phantom 4 RTK `RTK(...)` positions, DJI `longtitude`, older DJI `GPS(...)`, Matrice 300 and Autel are read. Height above take-off is read from older DJI and Mavic Air 2 / Air 2S files.

## Changed

- Projects use interpolated positions: each still is taken at the moment its GPS is looked up. Drones that log once a second no longer give several stills the same position.
- Near-duplicate frames are dropped by how far the picture moved, not by brightness pattern. This keeps frames from a moving pass. Reconstruction takes 20% to 45% longer on the flights tested, because more frames are kept.
- The engine's options, including the GPS accuracy prior, are recorded in the project record.
- The FFmpeg licence, build configuration and source notice are packaged in the installer (LGPL build, see *FFmpeg source*).

## Fixed

- A Fast project with ground control points now reports how well it fits them.
- A stopped project that is deleted no longer leaves its work running in the engine.
- `NODEODM_URL` is used by projects, not only by the engine check.
- A project whose engine address changed can be resumed.
- A coordinate written in exponent form (for example `1e308`) is no longer read as its prefix.
- Reconstruction archives that were cut off during download are no longer kept under their final name.
- Control-point and checkpoint files with long names, bad encodings or hostile content are refused with a reason.
- The map no longer shows "Part of the picture could not be read" for areas outside the orthophoto.

## Known issues

- **Camera heights can be wrong by metres.** On the same frames the engine sometimes solves a camera path that is tilted or bent. In the tests, the solved height minus GPS spread was about 0.1 m when good and 1.7 to 1.8 m when bad. posEye warns when this happens, but it does not fix it. The retry offer is shown when the warning appears. Do not use heights or volumes from a project without checking them against the warning and independent points. Details: [CAMERA_HEIGHT_FAULT.md](https://github.com/Atharv3142M/posEye/blob/19cc5a0161491f4296d97030bc6433a76c93ffaa/Docs/CAMERA_HEIGHT_FAULT.md).
- **Fast is not repeatable.** Two identical runs of the same 14 s clip gave models of 72,000 and 28,000 triangles. Results differ between identical runs.
- **Accuracy numbers are for one flight only.** Independent checks on one Phantom 4 RTK flight gave 0.37 to 0.39 m 3D RMS at Fast with three withheld targets. That is not an accuracy claim for posEye.
- **Comparison between flights is provisional.** Two identical 14-second runs of Path5 still show 2.4% of the overlap as changed by 2 m or more. 21% of the overlap is not measured and 27% has no heights. The stable-ground check fails at 4.9% against a 1% limit. Volumes are withheld where more than 10% is rough or next to a gap, or where heights or the camera path disagree. No pair of separate flights over one site has been tested yet.
- **The unsigned installer may be blocked.** Windows Smart App Control, where it is on, blocks unknown unsigned apps with no per-app exception. SmartScreen warns about unknown publishers. The installer is not code-signed.
- **Clean Windows 11 install has not been tested,** and engine setup on Windows 11 with Docker Desktop was not tested. Engine setup was tested on hosted Windows Server 2025 with Docker Engine in WSL 2 ([issue 13](https://github.com/Atharv3142M/posEye/issues/13)).
- **Resume and queue in the installed app with the real engine** passed on hosted Windows Server 2025 with Docker Engine in WSL 2, on 20 seconds of Path5 at Fast. It has not been run on a user's PC.
- **Two projects at once** are not offered. The engine runs one task at a time by default.
- **Frame filter trade-off.** On Path5 the new filter keeps 166 frames and covers about 12% less ground than the previous filter in the map.
- **Variable frame-rate footage has not been tested on real flights.** No licensed recording is available ([issue 18](https://github.com/Atharv3142M/posEye/issues/18)).
- **Older Autel recordings (legacy SRT format) have not been tested on real flights.** No licensed recording is available ([issue 18](https://github.com/Atharv3142M/posEye/issues/18)).
- **AV1 video does not open** unless a dav1d-capable build is used ([issue 154](https://github.com/Atharv3142M/posEye/issues/154)).
- **FFmpeg source.** The FFmpeg 9.1 and zlib sources are attached to this release (see *FFmpeg source* below).

## FFmpeg source

The installer bundles `ffmpeg.exe`, built by posEye from the FFmpeg 9.1 source for this release. It is licensed under the **GNU Lesser General Public License version 2.1 or later**, and contains no GPL component. Its only external library is zlib 1.3.1, under the zlib licence. The configure line, the build script and the SHA-256 of `ffmpeg.exe` are in `resources\ffmpeg-notices\` in the installer.

Source offered with this release:

- FFmpeg 9.1 source archive `ffmpeg-9.1.tar.xz` (SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`), with its signature `ffmpeg-9.1.tar.xz.asc`, signed by the FFmpeg release key `FCF986EA15E6E293A5644F10B4322F04D67658D8`. Also at https://ffmpeg.org/releases/ffmpeg-9.1.tar.xz.
- zlib 1.3.1 source (SHA-256 `17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c`), also at https://codeload.github.com/madler/zlib/tar.gz/refs/tags/v1.3.1.
- The build script `scripts/build-ffmpeg-windows.sh` from this repository's tagged commit.

The posEye licence, GPLv3, is in `LICENSE.txt` in the installer.

Earlier releases: v1.0.0 shipped a GPL build of FFmpeg from gyan.dev, described on its [release page](https://github.com/Atharv3142M/posEye/releases/tag/v1.0.0). v1.0.1 already shipped this same minimal LGPL build, described on its [release page](https://github.com/Atharv3142M/posEye/releases/tag/v1.0.1).

## Requirements

- Windows 10 or 11, 64-bit. The packaged app was tested on hosted Windows Server 2025 and not on a clean Windows 11 PC.
- Docker Desktop with the WSL 2 backend, and the NodeODM engine image `opendronemap/nodeodm:3.6.2`.
- No dedicated GPU is needed. The engine runs on the CPU. The engine's peak memory was 3.8 GB on the 20-second test clip at Fast; larger projects need more.

## Download and verify

The installer is `posEye.Setup.1.1.0.exe`. Its SHA-256 is in `SHA256SUMS.txt` on this release page. Check it before running:

```powershell
Get-FileHash -Algorithm SHA256 .\posEye.Setup.1.1.0.exe
```

## Testing

- Python pipeline and orchestrator tests, desktop tests and build, and the installer checks run in hosted CI on the tagged commit.
- Real engine, CPU only: the first 20 seconds of the Path5 flight at Fast, with NodeODM 3.6.2 (digest `sha256:fcd99eb…`). 48 of 48 frames aligned, engine exit 0, GPS RMSE 0.71 m. Run from source on Linux.
- Packaged app with the real engine: resume and queue passed on hosted Windows Server 2025 (Docker Engine in WSL 2).
- Upgrade over 1.0.0 and 1.0.1 with a saved project passed in hosted CI. Not run on a clean PC.
- Repeat build: every unpacked app file is identical in two builds of one commit. The installer's compressed stream differs, because of stored file times, which are documented in `Docs/REPEAT_BUILD_CHECK.md`.
- Projects made by 1.0.0 open, list, serve their model and export in this version (regression test).

Full evidence: [RELEASE_GATES_1.1.0.md](https://github.com/Atharv3142M/posEye/blob/19cc5a0161491f4296d97030bc6433a76c93ffaa/Docs/RELEASE_GATES_1.1.0.md).

## Changes since 1.0.1

Compare: [v1.0.1...v1.1.0](https://github.com/Atharv3142M/posEye/compare/v1.0.1...v1.1.0)
