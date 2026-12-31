# Release gates: 1.1.0 (stable)

Set 2026-12-31 from the beta gates (`Docs/RELEASE_GATES_1.1.0-beta.1.md`). Nothing is tagged, built for release or published by this document. Publishing is the owner's decision.

Decisions recorded 2026-12-31 by the owner (Atharv, in thread "Prepare the stable v1.1 release"):

1. **Release unsigned.** Installer signing (issue 15) is waived for stable, not passed. The stable keeps the notice that the installer is unsigned and may be blocked by SmartScreen or Smart App Control.
2. **Do not wait for more real footage.** Variable frame-rate and legacy Autel real-flight tests (issue 18) are waived for stable, not passed.
3. The clean Windows 11 install with Docker Desktop (issue 13) is waived for stable, not passed. This was decided on the coordinator's delegation on 2026-12-31.

The release notes must say what was not tested.

## Gates

| Gate | State | Evidence |
| --- | --- | --- |
| Python and desktop tests, typecheck, build | Pass | Main CI `52753775716` on cda42f6: all jobs success. |
| Installer builds, installs, runs and uninstalls | Pass, hosted CI | Same run, desktop job, `smoke-installed.cjs`. |
| Upgrade from 1.0.0 and 1.0.1, with a saved project | Pass, hosted CI | Same run: "Upgrade from the published 1.0.0 installer, with a saved project" and the 1.0.1 one, both success. Not on a clean personal PC. |
| Repeat build, unpacked app files byte for byte | Pass, hosted CI | Same run: "Repeat the installer build and compare hashes" success. Installer bytes may differ (`Docs/REPEAT_BUILD_CHECK.md`). |
| Packaged resume and queue with the real engine | Pass, hosted Windows Server 2025 | Run `52743725828` (1.1.0-beta.1 installer, SHA-256 checked, NodeODM 3.6.2 in Docker Engine on WSL2, 20 s of Path5): "both projects ready: real-first 48 frames, real-second 48 frames; real-engine resume and queue passed". Not Docker Desktop, and not a user's PC. |
| Engine first launch and offline retry | Pass, hosted Windows Server 2025 with WSL2 Docker | Run `52750806626`, recorded in `Docs/QUALIFICATION_v1.1.md`: Engine ready in one launch with the image absent; network cut during the download, then Retry setup in the same window, Engine ready without a restart. Not Docker Desktop. |
| Clean Windows 11 install, engine setup with Docker Desktop, SmartScreen | **Waived, not passed** | Issue 13 stays open. See the decision above. |
| Installer signed | **Waived by the owner (unsigned release), not passed** | Issue #15. The installer is unsigned, and Smart App Control or SmartScreen can block it. The beta gates say prerelease status is kept until signing and clean-PC validation are done, so signing still needs an owner decision (it needs a certificate and possibly spending). |
| FFmpeg source offer on the release page | **Open (text ready)** | Issue #162. Stable ships the minimal LGPL 2.1 build of FFmpeg 9.1 with zlib 1.3.1 (see step 3 below). The release page must link the two source archives. Publishing needs the owner. |
| Licensed variable-frame-rate and legacy Autel real-flight tests | **Waived by the owner, not passed** | Issue #18. No licensed footage yet. |
| Accuracy evidence | Limited | One flight (0.37 to 0.39 m 3D RMS at three withheld targets). Not an accuracy claim; the release notes must say so. |
| Known open issues on the release | Review at release | Issue #16 (pin dependencies and the FFmpeg build), #154 (AV1 needs dav1d; the app says AV1 does not open). Neither is a stable blocker on its own, but both go in the notes. |

## Release notes must say

- Engine setup was not tested on Windows 11 with Docker Desktop installed and closed. It was tested on hosted Windows Server 2025 with Docker Engine in WSL2.
- A clean Windows 11 install was not tested.
- The installer is unsigned. Windows SmartScreen or Smart App Control may warn or block it, and there is no per-app exception from posEye.
- The accuracy evidence is one flight.
- Camera heights can be wrong by metres when the engine bends the camera path; the app warns.
- AV1 video does not open.
- Variable frame-rate and legacy Autel footage have not been tested with real flights.

## Still between us and stable 1.1.0

1. ~~Installer signing (issue #15)~~ Waived by the owner: release unsigned.
2. ~~Real-flight coverage for variable frame-rate and legacy Autel footage (issue #18)~~ Waived by the owner.
3. **FFmpeg source offer (issue #162). Checked on main, 2026-12-31: the stable 1.1.0 ships the minimal LGPL build**, not the gyan.dev GPL build. CI builds `ffmpeg.exe` from the FFmpeg 9.1 source with `scripts/build-ffmpeg-windows.sh` (`--disable-everything`, zlib only), copies it into the installer, and fails the job if the notices say `--enable-gpl`. The offer is FFmpeg 9.1 (`ffmpeg-9.1.tar.xz`, signed) and zlib 1.3.1, both in `Docs/RELEASE_NOTES_v1.1.0.md`. The x265 source gap in `FFMPEG_SOURCE_GAP.md` and `LIBRARY_SOURCES.tsv` belongs to the v1.0.0 build, not to 1.1.0. Still to do: attach the two archives and the build script to the release, and approve the text.
4. Version strings to 1.1.0 (`apps/desktop/package.json`, `apps/orchestrator/pyproject.toml`, `ORCHESTRATOR_VERSION`, `installer/posEye.iss`, version resource), and a release-publish path for 1.1.0. Today's `release-publish.yml` only publishes 1.0.1 and 1.1.0-beta.1.
5. The stable release itself: tag, build from the tagged commit, record `SHA256SUMS.txt`, publish as latest. Owner only.
