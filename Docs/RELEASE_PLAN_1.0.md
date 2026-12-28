# posEye 1.0: stable release plan

**Decision:** Ship a reliable Windows desktop workflow before releasing experimental features. The existing 0.2.0 qualification is engineering evidence, not a public beta or proof of a clean installer. Keep the public download on the last published stable build until the 1.0 gate passes. An internal QA build is not a public beta.

## Product contract

Start with drone operators and GIS/civil labs doing visual site documentation, not cadastral or engineering survey. Supported target: currently serviced Windows 11 x64 with Docker Desktop/WSL2 using Linux containers, pending qualification on named hardware. Keep Windows 10 out of the support claim unless its exact configuration is still supported and independently qualified. An account or upload is not required for local processing after dependencies are provisioned; online setup normally requires access to the image registry. Do not imply Docker Desktop is bundled or automatically installed.

The stable path is video + matching SRT → input checks → local reconstruction → inspect the 3D result → save available GIS exports. Declare tested camera/SRT combinations, resource requirements, and preset-dependent outputs; never assume all cameras or all presets produce every format. If missing telemetry is permitted, explicitly offer relative units, not metres. Consumer GNSS does not establish survey accuracy. A GCP residual describes fit to input points, not independent validation. Gate the tagger separately and keep its in-memory drafts outside the default stable workflow unless persistence and recovery are verified.

## Work order

| Priority | Deliverable | Acceptance evidence |
| --- | --- | --- |
| P0-01 | Same-session Docker and NodeODM provisioning | Cold, stopped Docker with image absent: launch once, follow prompts if required, then see the pinned image load/pull, container health and Ready without relaunch. Artificial readiness after 90 seconds continues; failure and offline retry stay in app. |
| P0-02 | Packaged install, upgrade and uninstall | Clean Windows 11 without dev tools; upgrade from v0.1.9 with a saved project; previous outputs survive upgrade/uninstall; document supported return path. Verify SHA-256, embedded assets, exact commit, dependency versions and download URL. |
| P0-03 | Real-flight result | On the exact release candidate, try the [Path5 video and SRT](https://zenodo.org/records/17990832) plus the existing qualification fixture. Record capture conditions, hardware, runtime, retained/geotagged frames, output versions and projected CRS or relative mode. Open GLB in the desktop app, GeoTIFF in a GIS app and LAZ in a compatible viewer where generated. Use an independently surveyed dataset before making any accuracy claim. |
| P0-04 | First-run and project safety | No dead-end on missing WSL, offline registry, Windows container mode, occupied port, bad SRT, low disk or long setup. No duplicate pulls/jobs, changes to unrelated containers or loss of completed outputs. Retry/restart language must match actual behavior. |
| P0-05 | Dependency and release integrity | Resolve GPLv3 root LICENSE vs MIT README copy with maintainer intent; verify NodeODM/ODM notices against pinned upstream licenses; pin the exact bundled FFmpeg distribution, corresponding source and notices; review Docker Desktop terms. Audit current Electron/runtime dependencies and pin approved image digests before public release. Enable a monitored private issue route, not the .local fallback. |
| P1-01 | Import and jobs | New file always wins over out-of-order probe responses; don't silently keep the prior SRT. Invalid inputs show a next action before reconstruction. Interrupted jobs are terminal with a clear recovery action; cancel failures stay visible. |
| P1-02 | App design pass | Follow [Desktop UX brief](DESKTOP_UX_1.0.md). Render light and dark, test keyboard, scaling, asset availability and WebGL fallback in the packaged app. |
| P1-03 | User and maintainer docs | README quickstart, video/SRT guide, first-run and offline recovery, tested support table, accuracy definitions, troubleshooting and changelog. Add PR/issue templates and contributor quickstart. |

Treat all data loss, security/privacy issues, unusable default paths and repeated wrong output/scale as P0. Assign a named owner and independent verifier to every blocker. Triage other findings instead of promising zero bugs. Record explicit decision and workaround for any P1 exception; do not waive P0s.

## Execution record: 1.0.0

This file is the only release tracker. Update this section instead of adding status documents. Last updated 2026-12-27.

**Decision, 2026-12-27: owner chose to ship 1.0.0 now.** His words: "ship the v1.0.0 if there are any issues later on we will fix those in upcoming versions and move ahead". The clean Windows 11 test (P0-02, [issue 13](https://github.com/Atharv3142M/posEye/issues/13)) is **waived by the owner, not passed**. Unsigned, as decided on 2026-12-27 ([issue 15](https://github.com/Atharv3142M/posEye/issues/15)). The Smart App Control warning is in the release notes. Gate states below are as they stood on 2026-12-26, before this decision.

Test PC: Windows 11 Home 10.0.26200, 16 threads, 48 GB RAM (23 GB available to Docker), Intel UHD 730, Docker 29.10.1. It is a developer PC, **not** a clean install.

| Gate | State | Evidence or what is missing |
| --- | --- | --- |
| P0-01 First launch | **Partly verified** | Packaged app, Docker Desktop stopped, one launch: ready in 26 s. Also verified: Docker already running, second launch, engine container stopped while in use, Retry pressed three times (one recovery). Image absent, and a download cut partway then retried, both reached ready without a restart, on Linux from source (below). **Missing:** the same on a clean Windows PC ([issue 13](https://github.com/Atharv3142M/posEye/issues/13)). |
| P0-02 Install, upgrade, uninstall | **Partly verified** | Published v0.1.9 installed, a project made in it, then upgraded, opened, uninstalled and reinstalled: project files unchanged. The new app also ended the backend v0.1.9 leaves running. 1.0.0 ships unsigned by the owner's decision (below). **Missing:** clean PC, including the state of Smart App Control. |
| P0-03 Real flight | **Verified, quality limited** | Path5, below. |
| P0-04 Project safety | **Partly verified** | Cancel stops the engine task. Closing leaves no process and frees port 8765. Windows container mode: the installed app explains it (CI, Windows Server). Missing Docker, occupied port and low disk: unit tests only. |
| P0-05 Integrity | **Partly verified** | Licence: GPLv3, decided by the owner on 2026-12-26 ([issue 14](https://github.com/Atharv3142M/posEye/issues/14)). Build inputs are now pinned: Python packages by hash, FFmpeg by version and hash, CI actions by commit, the engine image by digest. Pillow fix still to come: on 2026-12-28 PyPI still listed 13.0.0 as the newest Pillow, and posEye does not use `ImageMath`. A test guards that (`apps/orchestrator/tests/test_dependency_guards.py`). Windows signing is wired into the build and verified in CI when the `WIN_CSC_LINK` secret is set; the certificate itself is not enrolled ([issue 15](https://github.com/Atharv3142M/posEye/issues/15)). Pillow ([issue 16](https://github.com/Atharv3142M/posEye/issues/16)). |

### Real flight: Path5 (4K, 64 s, one straight pass at about 13 m/s, 40 m up)

[Source](https://zenodo.org/records/17990832), CC BY 4.0. Run in the packaged app with NodeODM 3.6.2 on CPU. Outputs opened with GDAL and PDAL.

| | Fast, 1.5 fps | Balanced, 3 fps (defaults) |
| --- | --- | --- |
| Frames sampled / kept / with GPS | 96 / 80 / 80 | 192 / 96 / 96 |
| Cameras aligned | 80 of 80 | 96 of 96 |
| Total time | 5 min 50 s | 17 min 40 s |
| CRS (agrees with the SRT position) | WGS 84 / UTM 52N | WGS 84 / UTM 52N |
| GLB triangles | 9,345 | 207,323 |
| LAZ points | 652,340 | 6,270,446 |
| Orthophoto pixel | 0.08 m | 0.05 m |
| Model height | 279 m (stray points) | 37 m |
| Surface model, PDF report | No | Yes |

**Balanced** gives a coherent map of the whole flight ([orthophoto](screenshots/1.0/path5-orthophoto.jpg)), with noise on the water. **Fast** is only a coverage check here: the road and weir are recognisable, the park is broken. Nothing here measures accuracy.

### Repeat of the real flight on current code (2026-12-26)

Path5 again, Balanced at 3 fps, commit `28bb38b` run from source on Linux: 4 cores, 16 GB, CPU only, engine downloaded by tag (opendronemap/nodeodm:3.6.2); digest pinning is not done yet, see Docs/PINNED_INPUTS.md. Not the packaged app.

- 192 frames sampled, 96 kept, 96 with GPS, 96 cameras aligned in one connected model. 33 min 52 s.
- WGS 84 / UTM 52N; the outputs cover the flight's own positions. 200,613 triangles, 6,240,239 points, 5 cm orthophoto and surface model. Read with Rasterio (GDAL) and laspy.
- The model opens in the viewer in its real colours. Holes and noise on the water, as before.
- Exported GLB, orthophoto, surface model and PDF are byte-identical to the engine's files. **The LAZ was not:** posEye exported one preview tile with 41,906 points. Fixed, with a regression test.
- A 14 s clip without telemetry, Fast: finished in 4 min 15 s with no CRS, and the viewer shows model units, not metres.
- A telemetry file with no positions is accepted and gives 0 GPS frames. Cancelling during reconstruction left no task in the engine.

Accuracy is still not measured.

### First launch with no engine image (2026-12-26)

The real app and backend, run from source on Linux with Docker 29.10.2, an empty image store and `--no-sandbox` (needed as root there). This tests the setup logic, not Windows, Docker Desktop or the installer.

| Case | Result |
| --- | --- |
| Image absent | Downloaded by tag (not digest) with progress shown, ready 53 s after launch. |
| Network cut partway, restored, **Retry setup** pressed | Failure shown with its reason; ready 22 s after Retry, same app session. |
| Second launch, image and container present | Ready in 1.3 s. The interface shows it about 4 s later. |

### Build under test

Installer built from commit `73807eb`: 1.0.0-rc.1, unsigned, SHA-256 `3011336b7ed52498d977737eefb182dc9fc70750cb543953cfb71c87787fe47a`. Both flights and the cold start ran on earlier builds of the same day; the upgrade test ran on this one. Repeat them on the final candidate.

Automated: 177 Python tests passed and 1 skipped, 64 desktop tests passed, type check clean. `npm audit` for shipped packages: 0; the build tools have open advisories (`tar`, `semver`) that wait on electron-builder. `pip-audit`: Pillow CVE-2026-137940, a crash in `ImageMath`. posEye does not use `ImageMath`. The fix is listed for 13.1.0, which was not on PyPI on 2026-12-26.

### Defects found by running the real thing

1. Quality presets never reached NodeODM (all releases checked back to v0.1.5). Fixed.
2. Real DJI SRT files gave 0 of 1,919 positions. Fixed: 1,919 of 1,919.
3. The app stayed on "engine is not answering" after a successful start. Fixed.
4. Closing the app left the backend running. Fixed.
5. Models and exported GLBs were almost black. Fixed.
6. The LAZ export was one preview tile, not the full cloud. Fixed.
7. The duplicate filter discards half the frames at the default 3 fps. Open ([issue 17](https://github.com/Atharv3142M/posEye/issues/17)).

### CI failure of 2026-12-22, resolved

- Python: a masks test left a fake `ultralytics` in `sys.modules`, so later status checks raised `ValueError`.
- Desktop: Electron 42 and later download on first use, not during `npm ci`. Parallel test files unpacked `electron.exe` while the Draco test launched it (`error_code=18`, process could not be created). Not a sandbox or GPU fault, which is why `diag/electron-sandbox` could not reproduce it: it unpacked first.

CI now also installs the built installer on Windows Server, runs the app with its sandbox on, closes it, uninstalls it and checks that the project folder stays. First pass: [run 51945536992](https://github.com/Atharv3142M/posEye/actions/runs/51945536992). That runner has Docker in Windows container mode, and the installed app said so and explained how to switch.

### Decisions for the owner

1. **Signing: decided.** On 2026-12-27 the owner chose to ship 1.0.0 unsigned ([issue 15](https://github.com/Atharv3142M/posEye/issues/15)). Consequences:
   - Windows shows an "unknown publisher" warning. The release must publish the SHA-256 and say how to check it.
   - [Smart App Control](https://support.microsoft.com/en-us/windows/smart-app-control-frequently-asked-questions-285ea03d-fa88-4d56-882e-6698afdb7003), where it is on, blocks unsigned apps it does not know, with no exception for a single app. posEye cannot be installed on those PCs. The download page and release notes must say so. How often this happens to posEye has not been measured.
   - [SignPath Foundation](https://signpath.org/terms), free for open source, stays an option for a later version. It wants a project already released in the form to be signed.
2. **Clean Windows 11 test** ([issue 13](https://github.com/Atharv3142M/posEye/issues/13)). Needs a PC or VM without developer tools.

## Windows evidence record

Use a dedicated PC or VM with working nested virtualization. Capture Windows/WSL/Docker versions, user privilege level, candidate commit, installer hash, Smart App Control state, and date. Start from a clean snapshot and record these separately:

1. Docker installed, stopped; pinned NodeODM image absent. Keep posEye open. Confirm Docker prompt behavior, image pull and health. Repeat with startup lasting over 90 seconds.
2. Docker missing or WSL/virtualization unavailable. Document installer requirements and recovery; after prerequisite is supplied, use Retry setup where Windows does not require a reboot. Verify useful error, not generic spinning.
3. Pull blocked then network restored, daemon initially too slow, image already cached, offline archive preloaded, compatible existing NodeODM, unrelated service on port 3000. Verify there is no destructive change to unrelated resources. Test normal shutdown while idle and reopening without re-downloading.
4. Finish the paired real-flight path plus no-SRT/relative, bad SRT, interrupted job and failed saves. Reopen projects and inspect each generated export.
5. Upgrade v0.1.9 and uninstall the candidate without deleting user projects or unrelated Docker resources. Reinstall and reopen retained output. Record lack of any tested rollback separately from success.

Logs must be reviewed for sensitive paths, coordinates, usernames and credentials before sharing. GitHub CI/Windows Server is package-build evidence, not Windows-client Docker validation. Stage the artifact on a release candidate channel visible only to the QA group until the evidence is recorded. Publish v1.0.0 and change the download site only after maintainer approval, checksums and links agree, and the rollback/support owner is named. If a P0 appears post-launch, freeze promotion and point downloads to the last verified artifact; preserve project data and ship a patch.

References: [prior qualification](RELEASE_QUALIFICATION_v0.2.0.md), [existing procedure](RELEASE_PROCEDURE.md), [Docker Windows prerequisites](https://docs.docker.com/desktop/setup/install/windows-install/), [Docker Desktop terms](https://docs.docker.com/subscription-billing/desktop-license), [NodeODM license](https://github.com/OpenDroneMap/NodeODM/blob/master/LICENSE), [FFmpeg distribution guidance](https://www.ffmpeg.org/legal.html).
