# Release gates: 1.1.0-beta.1

Rehearsal checked 2026-12-28 on main at 1f3bc26. The first checks ran on 7fe1989. Nothing is tagged or built for release. Nothing is tagged, built for release or published. Publishing is the owner's decision.

Section numbers refer to the engineering mandate, section 10 (1.0.1, 1.1.0-beta.N, 1.1.0-rc.N).

## 1. Gates for a beta (section 10, 1.1.0-beta.N)

A beta may be published when package and test checks pass and known gaps are disclosed. Not "latest".

| Gate | State | Evidence |
| --- | --- | --- |
| Version strings agree | **Pass** | `apps/orchestrator/tests/test_release_versions.py` checks package-lock, pyproject, `ORCHESTRATOR_VERSION`, `posEye.iss` and the version resource. Run on 7fe1989: passes. |
| Python tests | **Pass** | `pytest apps/pipeline apps/orchestrator` on 1f3bc26: 606 passed, 1 skipped, 39 s, Linux, Python 3.13. |
| Desktop tests and build | **Pass, Linux** | `npm test` as a non-root user under xvfb on 1f3bc26: 156 passed, 2 skipped, 0 failed. `npm run build` passes. Windows CI covers the packaged build. |
| Real engine, CPU, current main | **Pass, source run (1f3bc26 rehearsal)** | Orchestrator API on 1f3bc26, NodeODM 3.6.2, 20 s Path5 at Fast, submitted through the API: ready, 48 kept and placed. Quality report, map, assets and cloud endpoints answer. Measurement is withheld because the camera heights warn (1.19 m spread). The height retry produced a linked project with spread 0.10 m; the comparison endpoint answers and reports the engine options as different. The earlier run on 7fe1989 is below. | `scripts/benchmark/reconstruct.py`, first 20 s of Path5 (zenodo 17990832), `--preset fast`, NodeODM `3.6.2` (digest `sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720`). 61 sampled, 13 duplicates, 48 kept, 48 aligned, 1 component, engine exit 0, engine time 238 s, engine peak 3.83 GB, GPS RMSE 0.71 m, max 1.95 m. Linux, 4 cores, 15 GB. Not the packaged app. |
| Packaged app installs, runs and removes | **Not run** | CI installs and smoke-tests the installer (`smoke-installed.cjs`). Needs the release build. |
| Clean Windows 11 install | **Not done** | Issue 13. Waived for 1.0.0 by the owner; still open for 1.1. |
| Upgrade from 1.0.0 | **Partly, extended** | On 1f3bc26 the project made by the v1.0.0 source opens as ready and serves its model (9.5 MB). The packaged install-over-1.0.0 test is in CI (`smoke-upgrade.cjs`). A packaged run with a real saved project on a clean PC is **not run**. | Regression test: a project saved by v1.0.0 opens, lists, serves its model and records its manifest as made by an earlier version (commit 5c9b5c2). A packaged install-over-1.0.0 test with a saved project is **not run**. |
| Open 1.0.0 projects | **Pass, test** | Same regression test. Finished 1.0.0-era projects open and export. |
| Offline and retry | **Partly** | Docker lifecycle matrix (`f3d4a50`, PR 56, 63) with real local Docker where it answered; mocked where it only drove the state machine. Clean-PC run missing (issue 13). |
| Resume and queue with the real engine in the packaged app | **Not done** | Stand-in engine in CI (`smoke-resume.cjs`). Real-engine run on a Windows Docker host still needed. |
| Installer name, checksum, SBOM, notices | **To check on the release PR** | `SHA256SUMS.txt` is produced by the release build. Notices: `THIRD_PARTY_NOTICES.md`, `third_party/ffmpeg-notices/`. The SBOM step (`make_python_sbom.py`) ran in CI during PR 58. Record the hashes after the build. |
| Repeat build of the installer | **Rule accepted, check in place** | Acceptance rule (recommended by the coordinator, accepted by Atharv for the stable v1.1): every unpacked app file must match byte for byte between two builds of one commit, and the main-branch build fails if one does not. Installer bytes are not required to match; the known differences and their causes are listed in `Docs/REPEAT_BUILD_CHECK.md`. Evidence: run 52598581471 (5025a46): unpacked app bytes equal in all 86 files. |
| FFmpeg licence and source offer | **Open** | Notices are packaged (PR 81). Library sources are fetched, pinned and bundled by `scripts/fetch-library-sources.sh` (commit 7fe1989). The release page must link them. See `FFMPEG_SOURCE_GAP.md`. |
| No new P0 or P1 regression | **Open** | Desktop UI audit and polish merged (PR 60, 87, 90). No unresolved P0 is known. |
| Docs reliable | **Fixed here** | `SECURITY.md` supported-version table and `installer/README.md` artifact name corrected in this PR. |

**Result (rehearsal on 1f3bc26): all suites pass and the real-engine path works end to end. The beta can be published when the owner approves and the release build records checksums and the FFmpeg source link. Clean-PC and packaged real-engine tests are not done, and the beta must say so.**

## 2. Known limitations (disclosed in the release notes)

1. Camera heights can be wrong by metres when the engine bends the camera path (`CAMERA_HEIGHT_FAULT.md`). A warning is shown; no fix is made by default.
2. Fast is not repeatable between identical runs.
3. Accuracy evidence is one flight (0.37 to 0.39 m 3D RMS at three withheld targets). Not an accuracy claim.
4. Volumes and cut/fill carry a repeatability warning. No real repeat-flight pair tested end to end.
5. The installer is unsigned. Smart App Control can block it.
6. Clean Windows 11 install not tested (issue 13).
7. Packaged resume and queue with the real engine not tested.
8. Two projects at once not offered.
9. The frame filter covers about 12% less ground on Path5 in the map; the owner has not judged it.
10. No licensed variable-frame-rate or legacy Autel real-flight test (issues 18, and the VFR gap in the engineering log).

## 3. Decision: is a 1.0.1 patch needed?

Yes, a 1.0.1 patch is warranted. It is limited to the items below. It should be published only after the owner approves, and 1.0.0 itself stays unchanged.

| Candidate | Severity | Applies to 1.0.0? | Evidence | Decision |
| --- | --- | --- | --- | --- |
| FFmpeg GPL source offer | Licence compliance: 1.0.0 distributes a GPL binary without a source offer on its release page | Yes | `FFMPEG_SOURCE_GAP.md` | **Include.** Attach the signed FFmpeg 9.1 source archive and link the library sources, and add the notice to the 1.0.0 release notes. The notes can be edited without a new build; a new installer is only needed if its contents change. |
| Cut-off engine archive kept under its final name (`23b8b8c`) | Silent wrong output: a partial download looks finished, so results can be missing with no error | Yes | Applies cleanly to tag v1.0.0. Its `test_download_integrity.py` passes on v1.0.0. Its CPU smoke test does not, because it needs the 1.1 frame filter. | **Include.** Port with the download test only. |
| Exponent-form coordinate read as its prefix (`9541f62`, the `srt.py` part) | Silent wrong position for drones that write `1e308`-style numbers | Yes | Does not cherry-pick cleanly; conflicts in `srt.py`, `main.py`, `ENGINEERING_LOG.md`. The regex change alone is small. | **Include, hand-ported**, with its telemetry test. |
| Tagger point-name limit (`84eda4e`) | Low: a long name is refused, not stored wrongly | Yes, conflicts in `gcp.py` | Hostile-input tests only | **Leave for 1.1.0.** |
| Camera-height warning (`a77a098`) | Warning only | Yes | Does not change results | **Leave for 1.1.0.** It is a warning, not a fix. |

Not a 1.0.1 candidate: anything from the v1.1 or v1.2 features (map, measurements, compare, point cloud), per mandate section 10.

Backport work is not started. It is the next task if the owner approves the 1.0.1 plan.

## 4. Steps the owner has to take (not done by this thread)

- Approve publishing the 1.1.0-beta.1 prerelease (not "latest").
- Approve the FFmpeg source offer on the 1.0.0 page and in the beta.
- Approve the 1.0.1 patch scope above.
- Run the clean Windows 11 install test with Docker absent, then with the image absent, from the packaged build (issue 13).
- Run one packaged upgrade over 1.0.0 with a saved project, then uninstall and reopen.

## 5. Release steps (do not run until approved)

1. Merge this PR and the working branch into main.
2. Build the installer from the tagged commit: `npm run dist` in `apps/desktop`, then CI on that commit.
3. Record `SHA256SUMS.txt`, installer size and the source commit in the release notes.
4. Tag `v1.1.0-beta.1` on that commit. Publish as a pre-release. Do not mark it "latest".
5. Cloud sessions cannot create releases. Publish from the owner's PC.

## 6. Rehearsal log, 1f3bc26

- Python: 606 passed, 1 skipped.
- Desktop: `npm test` 156 passed, 2 skipped, 0 failed, as a non-root user under xvfb; `npm run build` passes.
- Real engine, video to finished project: one API job on 20 s of Path5 at Fast. Result: 61 sampled, 13 rejected for little movement, 48 kept, 48 placed by the engine, 299 s processing.
- Heights: camera heights differ from GPS by 1.19 m (spread), so the app warns and withholds the measurement. The retry (GPS accuracy 1) gives 0.10 m spread, and it is a linked project; the original is kept.
- Comparison endpoint for the two projects answers. It reports the engine options as different, so the two runs are not repeats.
- The v1.0.0 project opens and serves its model on 1f3bc26.
- Desktop app under xvfb, from source (Electron 45, dev window): start screen and engine check, project list, finished project map with withheld measurements and their reasons, the height retry offer, the compare refusal, the export menu, settings and the licence view, the v1.0.0 project (its replay says there is no frame record), and the new-project screen with a clip and SRT (video readable, positions and length mismatch warned). Screenshots are in the project files under `ui-check/`.
- Found and fixed: a finished run of 299.6 s showed as `4m 60s` (now `5m 0s`), and the compare refusal read "cannot be compared: The before…" (now a full stop). PR 134.
- Not checked: the 3D view. Electron cannot create a WebGL context in this container, even with SwiftShader flags, so the 3D view and its "Try again" path are untested here.
- Noted, not changed: the height reference reads "unknown: the checkpoints have no stated coordinate system" (lower case after the label; the string is shared with the API and its test). The export menu shows "Quality report: Not generated" for a Fast project without saying why. Compare and the new-project screen log HTTP 409 responses to the console; these are expected refusals.
- Not done: the packaged app, the clean Windows 11 run, and the FFmpeg switch. After the switch, repeat the FFmpeg-related checks and the final installer.
