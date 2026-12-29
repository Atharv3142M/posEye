# posEye 1.1.0-beta.1

> **Pre-release, not stable.** This beta is for testing. It is not the latest release, and it is not tagged or published yet. The stable download is [v1.0.0](RELEASE_NOTES_v1.0.0.md). Copy your projects before you test. Projects saved by this beta gain new records, and older versions do not read those records.

posEye turns drone video and telemetry into georeferenced 3D models and GIS outputs, on your own PC. This beta adds an offline 2D map, heights, measurements, an accuracy check against independent points, resume, a project record and a comparison of repeat runs.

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
- The bundled FFmpeg is a minimal LGPL 2.1-or-later build of FFmpeg 9.1 (`ffmpeg.exe`), built by posEye from the verified source with zlib 1.3.1. It replaces the gyan.dev GPLv3 build that 1.0.0 shipped. Its licence text, build configuration and source offer are packaged in the installer.
- AV1 video no longer opens. 1.0.0 read AV1 through the gyan build; the minimal build has no AV1 decoder. posEye shows a message for AV1 files: convert the video to H.264 or HEVC and try again.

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

- **Camera heights can be wrong by metres.** On the same frames the engine sometimes solves a camera path that is tilted or bent. In the tests, the solved height minus GPS spread was about 0.1 m when good and 1.7 to 1.8 m when bad. posEye warns when this happens, but it does not fix it. The retry offer is shown when the warning appears. Do not use heights or volumes from a project without checking them against the warning and independent points. Details: [CAMERA_HEIGHT_FAULT.md](CAMERA_HEIGHT_FAULT.md).
- **Fast is not repeatable.** Two identical runs of the same 14 s clip gave models of 72,000 and 28,000 triangles. Results differ between identical runs.
- **Accuracy numbers are for one flight only.** Independent checks on one Phantom 4 RTK flight gave 0.37 to 0.39 m 3D RMS at Fast with three withheld targets. That is not an accuracy claim for posEye.
- **Comparison between flights is provisional.** Two identical 14-second runs of Path5 still show 2.4% of the overlap as changed by 2 m or more. 21% of the overlap is not measured and 27% has no heights. The stable-ground check fails at 4.9% against a 1% limit. Volumes are withheld where more than 10% is rough or next to a gap, or where heights or the camera path disagree. No pair of separate flights over one site has been tested yet.
- **The unsigned installer may be blocked.** Windows Smart App Control, where it is on, blocks unknown unsigned apps with no per-app exception. SmartScreen warns about unknown publishers. The installer is not code-signed.
- **Clean Windows 11 install has not been tested.** Docker and NodeODM setup on a PC without developer tools is not yet verified ([issue 13](https://github.com/Atharv3142M/posEye/issues/13)).
- **Resume and queue in the installed app with the real engine** are tested only with a stand-in engine in CI. The engine's Linux container cannot run on the Windows CI machines.
- **Two projects at once** are not offered. The engine runs one task at a time by default.
- **Frame filter trade-off.** On Path5 the new filter keeps 166 frames and covers about 12% less ground than the previous filter in the map. The owner has not yet judged whether this is acceptable; it may not suit every flight.
- **Variable frame-rate footage** has no licensed real-flight test yet.
- **Licensed Autel footage** for the legacy SRT format is not available ([issue 18](https://github.com/Atharv3142M/posEye/issues/18)).
- **AV1 video does not open** in this beta, unlike 1.0.0. The message says so.
- **FFmpeg source.** The FFmpeg 9.1 source archive (SHA-256 `1A4D394AE63D190A526CD052EB4415C156B5C5E2DF37EFAB41A7DE0B8FDE2433`), the zlib 1.3.1 source (SHA-256 `17e88863f3600672ab49182f217281b6fc4d3c762bde361935e436a95214d05c`) and the build script are in the release bundle. The release page must link them before this beta is published.

## Requirements

- Windows 10 or 11, 64-bit. Tested on Linux from source only in this release; the packaged Windows app has not been tested on a clean PC.
- Docker Desktop with the WSL 2 backend, and the NodeODM engine image `opendronemap/nodeodm:3.6.2`.
- No dedicated GPU is needed. The engine runs on the CPU. The engine's peak memory was 3.8 GB on the 20-second test clip at Fast; larger projects need more.

## Download and verify

The installer is `posEye.Setup.1.1.0-beta.1.exe`. Its SHA-256 is recorded in the release bundle's `SHA256SUMS.txt` once the installer has been downloaded from CI and checked. Check it before running:

```powershell
Get-FileHash -Algorithm SHA256 .\posEye.Setup.1.1.0-beta.1.exe
```

## Testing

- Python pipeline and orchestrator tests: 633 passed, 1 skipped, on commit 5e5d7f3 of main (run locally on Linux).
- Windows CI on 5e5d7f3 (run 52398375436): pipeline and orchestrator tests, the desktop installer with install, run and uninstall, the FFmpeg minimal build, lint: all passed.
- Desktop tests on 5e5d7f3: 164 passed, 2 skipped, 0 failed, as a non-root user under a virtual display (Linux). Typecheck and build pass.
- Real engine, CPU only, on 5e5d7f3: the first 20 seconds of the Path5 flight at Fast, with NodeODM 3.6.2 (digest `sha256:fcd99eb…`). The job reached ready, 48 frames kept, 48 aligned. Run from source on Linux with that machine's ffmpeg, not the shipped Windows build.
- Earlier run on 7fe1989: 48 of 48 aligned, GPS RMSE 0.71 m.
- Projects made by 1.0.0 open, list, serve their model and export in this version (regression test).

Full evidence: [RELEASE_GATES_1.1.0-beta.1.md](RELEASE_GATES_1.1.0-beta.1.md).

## Changes since 1.0.0

Compare: [v1.0.0...v1.1.0-beta.1](https://github.com/Atharv3142M/posEye/compare/v1.0.0...v1.1.0-beta.1)
