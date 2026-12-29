# posEye engineering execution log

This is the single living log for engineering work. Add an entry for each milestone. Do not write a new report for each small change. The release matrix is at the end of this file. The 1.0 release record stays in [RELEASE_PLAN_1.0.md](RELEASE_PLAN_1.0.md). The repository inventory is in [REPOSITORY_INVENTORY_2026-12-28.md](REPOSITORY_INVENTORY_2026-12-28.md).

---

## 2026-12-28, section 4.3 closed: hostile control points, footage gap

- **Base:** main at `41a0b99`, after PR #65.
- **Objective:** finish the hostile-input pass over control-point and checkpoint files, and look for openly licensed variable-frame-rate drone footage.

### Done

- **Control-point file:** a point name longer than 64 characters (the in-app tagger's limit) was accepted. It is refused now with a message. Tests: `test_gcp_hostile_input.py`, 16 cases (empty, undecodable, NaN, overflow, mask as frame, path-like and full-width names, header injection, oversize, comment-only, BOM and CRLF accepted).
- **Checkpoint file:** same validator and same tests (role `checkpoint`). The desktop CSV importer (`utils/gcpTagger.ts`) is more permissive than the server: it accepts hex numbers such as `0x1F` and empty ids. The server re-validates every file before use, so nothing unvalidated reaches the engine. Not changed.
- **Checks:** 475 passed, 1 skipped on the rebased tree.

### Open, not changed

- **Pixel bound is inclusive.** `validate_gcp_file` accepts a pixel at exactly the image width or height, which is one past the last pixel. Changing it needs the origin convention of the engine's GCP file checked first (top-left or centre). Not changed without evidence.
- **Empty point id in the CSV import** is accepted and becomes an unnamed point.

### Variable-frame-rate footage: not found

- The telemetry note lists zenodo 17990832 (Path1, 3, 4, 5) with 30 Hz SRTs, but no video with them.
- A quick search found an openly licensed (CC BY 4.0) Finnish rescue-service drone set on Zenodo. Its SRT files and frame rate were not confirmed, and it is 8.3 GB.
- The DroneZaic set on Dryad has SRTs with DJI clips, but its licence was not shown.
- No footage was confirmed to be variable-rate, SRT-tagged and openly licensed. Real VFR coverage stays an open gap. The timing behaviour is tested with synthetic VFR clips (`test_timing_truth.py`).

### Section 4.3 status

Closed for this milestone, with the gap above stated. Covered: download integrity, engine-cancel retry on delete, progress order, telemetry exponent misread, telemetry holes and duplicates, malformed metadata, CRS and axis order on the UTM track path, crash recovery (existing tests), memory preflight, GCP and checkpoint hostile input, and engine options reaching the engine.

Not covered by real footage or a packaged run: real VFR drone video, the packaged Windows app, a real engine run.

---

## 2026-12-28, section 4.3 second slice: timing, telemetry, CRS, memory

- **Base:** main at `edf50b1` (PR #62). Everything here is on top of it.
- **Host:** Linux cloud container, Python 3.13.18, ffmpeg from `/usr/local/bin`, Node 22. No GPU, no Windows.

### Checks run

| Check | Result |
|---|---|
| `python -m pytest -q` at repository root | 459 passed, 1 skipped (fixture absent) |
| Renderer `tsc --noEmit` and `npm run build` | pass |
| Malformed SRT probe (empty, garbage, BOM, out-of-range, reversed times, truncated, NaN, bad date, altitude only) | no exceptions; one wrong value found, below |

### Fixed

- **`latitude: 1e308` was read as `1.0`.** The number pattern stopped at the `e`, so a corrupt value silently placed the drone at latitude 1. Latitude, longitude and absolute altitude now need the number to end there; otherwise the value is missing. Test: `test_telemetry_gaps.py`.
- **Memory preflight.** Jobs and resumes now refuse with 507 and a clear message when less than 2 GB of memory is available, beside the existing disk check. Checked when the request arrives; other programs may use memory later. Tests: `test_memory_preflight.py`.
- **"Engine still stopping" line in the app.** Delete shows the notice when the response says `engineStopping`. File: `apps/desktop/src/renderer/pages/ProjectsList.tsx`. Typecheck and build pass; not clicked in the packaged app.

### Verified with known truth (no change needed)

- **Variable frame rate:** a clip made of solid colours shown for known times is extracted at 2 fps. Each still shows the colour that was on screen at its time, skipping still on a colour change. Test: `test_timing_truth.py`.
- **Rotation:** a clip with a 90 degree display matrix probes as rotated, and its stills come out upright (240x320 from 320x240). Same file.
- **Gaps and duplicates:** a 5 s hole is not bridged; a repeated cue is kept once; a span inside a recording is interpolated between its neighbours. Test: `test_telemetry_gaps.py`.
- **Axis order:** a London track lands at about 701 km easting and 5 709 km northing in UTM 30N, and moving north raises northing. Test: `test_axis_order.py`.
- **Engine options:** the four UI quality choices map to the four backend presets, and their descriptions match what each preset does. The request fields reach the job. Existing test checks the options reach the engine.
- **Crash recovery:** covered by the existing resume and state-machine tests (`test_resume.py`, `test_state_machine.py`). Not extended in this slice.

### Not verified

- Real licensed footage with variable frame rate from a drone. The fixtures are synthetic.
- Packaged Windows app, the real engine, and RAM use during a real run.
- CRS: only the UTM track path was checked; GCP header parsing was not re-audited here.

### Next

1. Real VFR drone footage (licence needed from Atharv or a public source) to confirm the timing test on a real encoder.
2. Malformed GCP and checkpoint CSVs against the same kind of hostile input.
3. Decide whether the memory threshold (2 GB) should scale with the preset.

---

## 2026-12-28, core pipeline and data correctness (P0 section 4.3)

- **Base:** main at `77a4096` (PR #57). The earlier PR 59 on the old v1.1 branch was ported here, because main is the target for new work.
- **Host:** Linux cloud container, 4 vCPU, Python 3.13.18, ffmpeg from `/usr/local/bin`. No GPU, no Windows, no Docker, no real NodeODM engine.
- **Objective:** audit telemetry parsing, frame timing and job lifecycle for correctness defects; add regression tests; add a CPU-only end-to-end smoke test.

### Checks run

| Check | Command | Result | Exit |
|---|---|---|---|
| Baseline before changes (79ilje) | `python -m pytest -q` from repo root | 418 passed, 1 skipped | 0 |
| Regression test on old code | `pytest apps/orchestrator/tests/test_download_integrity.py` before the fix | 1 failed: a cut transfer left `all.zip` at its final name | 1 |
| After the fix, merged with main | `python -m pytest -q` from repo root | 439 passed, 1 skipped | 0 |

### Findings

- **Fixed:** `NodeODMClient.download_asset` streamed the reconstruction archive directly to `all.zip`. A cut transfer left a partial file that looked finished. It now writes `all.zip.part` and renames it only when complete.
- **Checked, no defect:** SRT parser (DJI, Autel, Matrice and Phantom formats, `H ` height alternative, lat/lon swap, zero-fix handling, date-line guard, duplicate cues). A probe with edge-case text gave correct values.
- **Fixed:** deleting a project whose engine task could not be cancelled removed the folder and forgot the task, so the engine kept running it and delayed the next project. The task is now recorded in `engine_cancel_pending.json` before the folder goes, a 5 s cancel is tried, and a background retry (with growing pauses, and again after a restart) keeps trying until the engine confirms. The delete response carries `engineStopping`. The desktop app does not show this yet.
- **Fixed:** extraction's own `validating` progress message after the job had moved to `extracting` was rejected by the state guard, with a warning on every run. It is now mapped to `extracting`. The smoke test asserts no state warning is logged.
- **Checked, no defect:** `NodeODMClient.cancel_task` swallows its own errors and returns False, so `JobStore.delete` cannot crash on an unreachable engine.
- **Not done:** RAM preflight (disk space is checked in `main.py`, RAM is not). Audit of whether each UI engine option reaches `presets.py` and the engine. Variable frame rate and rotation with known truth. Missing and duplicate telemetry samples. CRS and axis order checks. Crash recovery beyond the existing tests.

### Added

- `apps/orchestrator/tests/test_download_integrity.py`: a local server closes a 100 KB archive after 5 KB. Asserts no file is left at the final name.
- `apps/orchestrator/tests/test_cpu_smoke.py`: a 16 s synthetic clip goes through real ffmpeg extraction, SRT geotagging and GLB conversion. Only the NodeODM engine is stubbed. Asserts `ready`, every kept frame geotagged, and a GLB written. Takes about 1 s and skips without ffmpeg.

### Verified

- Python suite passes on the merged tree (Linux, Python 3.13).
- The download regression test fails on the old code and passes on the fix.
- The smoke test runs real ffmpeg, EXIF/SRT and GLB code on CPU.

### Unverified

- The real NodeODM engine: the smoke test stubs it. Engine output is not repeatable between identical runs (see `checkpoints.md` in project memory), so nothing here measures accuracy.
- Windows packaged app and the NSIS installer.
- Variable frame rate, rotated and non-UTC telemetry clocks with real licensed footage: no fixture was added in this milestone.
- Queue cancellation and resume during a real engine run: covered only by the existing fake-engine tests.

### Blockers

- None for the Python side. Real engine and Windows checks need the maintainer's PC.

### Regression risks

- The `.part` file is written beside `all.zip` in the job folder. A leftover `.part` from a crash is not cleaned up on startup; it is overwritten on the next download.
- The smoke test depends on the local ffmpeg build and its `testsrc2` filter.

### Next 3 tasks

1. Show `engineStopping` in the desktop app's delete flow and add a RAM preflight beside the disk check.
2. Audit that every UI engine option reaches `presets.py` and the engine request.
3. Add synthetic VFR and rotated clips with known frame times, and check geotags against them.

---

## 2026-12-28, baseline and repository hygiene (P0 section 1 and 3)

- **Source SHA at start:** `fddc602ba7cfbd4584386d8eb25953c996fe9aa5` (main, PR #52). CI run 52311340665 on this SHA: success.
- **Objective:** establish ground truth, record baseline results, inventory the repository, fix stale release metadata in the README, and commit this log.
- **Host:** Linux cloud container, 4 vCPU, 15 GB RAM, 58 GB free disk, no GPU, no Docker, no Windows. Node 22.24.0, Python 3.13.18.
- **Not the CI toolchain:** CI runs Python 3.11 and Node 24 on Windows. The results below are from Linux and are not packaged Windows results.

### Checks run

| Check | Command | Result | Exit |
|---|---|---|---|
| Desktop unit and security tests | `npm ci --ignore-scripts`, then `npm test` as a non-root user under `xvfb-run -a` | 101 of 101 pass | 0 |
| Desktop unit tests as root, no display | `npm test` as root | 100 of 101 fail. The Electron Draco integration test fails because Electron refuses to run as root without `--no-sandbox`, then without a D-Bus or display. Environment only, not a code defect. | 1 |
| TypeScript typecheck | `npx tsc --noEmit` | no errors | 0 |
| Vite production build | `npm run build` | built in 2.0 s. Chunk-size warning only. | 0 |
| Python pipeline and orchestrator tests | `python -m pytest apps/pipeline apps/orchestrator -q` (Python 3.13, editable installs) | 435 passed, 1 skipped (fixture `results/test7.glb` absent, as documented) | 0 |
| Relative links in all Markdown | script over 61 `.md` files, 84 relative links | 0 broken, case checked on the Linux filesystem | 0 |
| Secret pattern scan over tracked files | regex for AWS, GitHub, Slack, private key and generic API key forms | no match | n/a |
| Tracked binary and generated files | `git ls-files` against build, cache, log and media patterns | 3 test fixtures found, all intentional (see inventory) | n/a |

### Not run yet

- Installed `npm run dist` (NSIS build) and the Windows Python lock install (`requirements-windows.lock`): Windows only. The CI workflow builds them on `windows-latest`.
- Clean clone install from scratch on Windows.
- Lint: the repository defines no lint command.
- Dependency audit (`npm audit` reports vulnerabilities at install; not triaged here).
- Dead-code audit across Python and TypeScript.

### Changes in this milestone

- `README.md`: release badge v0.1.9 changed to v1.0.0. The release section now describes the stable 1.0.0 installer with its SHA-256 from the GitHub release digest. "Electron 32" changed to Electron 45, which matches `apps/desktop/package.json`. The GPU row now states that processing runs on the CPU, and that the GPU image is used only when an NVIDIA GPU and container runtime are detected.
- `.gitignore`: exception for the two history test fixtures, which are intentionally tracked.
- `Docs/REPOSITORY_INVENTORY_2026-12-28.md`: added. Branch, PR, tag and tracked-file inventory.
- `Docs/ENGINEERING_LOG.md`: added (this file).

### Verified

- Desktop tests, typecheck and build pass on the source SHA above (Linux, non-root, virtual display).
- Python tests pass on the source SHA above (Linux, Python 3.13).
- All relative links in Markdown resolve.
- The v1.0.0 installer digest in the README is copied from the GitHub release asset digest. The file itself was not downloaded, so the hash is not checked against the bytes.

### Unverified

- The NSIS installer and the Windows Python lock install. These need a Windows runner or the maintainer's PC.
- The README "Electron 45" and "Python 3.11" statements against the packaged binary. They match the configuration files only.

### Blockers

- Deleting branches and changing protections: no explicit policy. Branch deletion is left as a reviewable list for the owner.
- Creating or editing GitHub releases: cloud sessions are refused with HTTP 403. Release work needs the owner's PC or the owner.
- Clean Windows 11 first-launch test (#13) and signing (#15): need Windows hardware and credentials.

### Regression risks

- None from this milestone. The changes are documentation and `.gitignore` only; no code changed.
- Python 3.13 here versus 3.11 in CI could hide version-specific failures.

### Next 3 tasks

1. Run the Windows CI lane for this branch and confirm the packaged build, then record the run in the release matrix.
2. Owner decision on the 14 merged branch deletion candidates and the unmerged closed PR branches (see inventory).
3. Audit dead code and unused dependencies (section 3, item 4) in separate commits, starting with Python modules that have no importers.

---

## 2026-12-28, engine setup cancellation (P0 section 4.1, issue #13)

- **Source SHA at start:** `fddc602`; branch merged with `origin/main` at `7bfda47` (PR #54) before the PR.
- **Objective:** let the user cancel the Docker and NodeODM setup at any step; keep Retry safe afterwards. Audit of the existing lifecycle showed single-flight provisioning, port and foreign-container checks, a bounded Docker wait and a pull stall timeout already exist, so this change adds only the missing cancellation.
- **Checks:** `npm test` in `apps/desktop`: 108 of 109 pass. The one failure is the Draco Electron test, which fails the same way on the unchanged base (Electron refuses to run as root without `--no-sandbox`). The new `tests/engine_cancel.test.cjs` has 8 tests, all passing. `npx tsc --noEmit`: no errors.
- **Not verified:** real Docker Desktop cancel on Windows (stop mid-pull, daemon restart) and the packaged app. Needs a clean Windows PC (#13). Cancel during `docker load` waits for the load to finish.
- **Blockers for #13:** no clean Windows 11 machine. The Windows dev PC is not to be used for installs without Atharv's OK.
- **Next:** the one-launch lifecycle still needs the mocked state-machine matrix from section 4.1 (stopped, absent, port busy, offline, restart) beyond what the existing tests cover.

## 2026-12-28, one-launch lifecycle test matrix (P0 section 4.1, issue #13)

- **Source SHA at start:** `45652fd` (main, includes PR #56 cancellation).
- **Tests:** `apps/desktop/tests/engine_lifecycle_matrix.test.cjs`, 13 tests. Tests marked `[real daemon]` run against a local Docker engine (Docker 29.10.2, Linux). Tests marked `[mocked]` drive the state machine with fake Docker operations and do not prove Docker Desktop behaviour. Real-daemon checks: an absent image is pulled (alpine:3.20), and an unreachable registry (refused connection on 127.0.0.1:1) is classified as offline.
- **Bugs fixed:** (1) Docker's transport errors ("failed to do request") were classified as a generic engine error, not "check your connection". (2) Image references with a registry port (`host:5000/name:tag`) were split at the first colon and failed as an invalid tag; the pull and the digest re-tag now split at the last colon after the last slash.
- **Desktop suite:** 121 of 122 pass. The Draco failure is environmental (Electron refuses to run as root without `--no-sandbox`).
- **Not verified:** port busy (covered by an existing main-process check only), Docker Desktop restart on Windows, and the packaged app on a clean Windows PC (#13). The exact steps for that run are in issue #13.

## Release matrix

| Version | Tag | Pre-release | Platform and hardware | Test method | Artifact and evidence | Status |
|---|---|---|---|---|---|---|
| 1.0.0 | v1.0.0 | no (stable) | Windows 11 x64, developer PC (16 threads, 48 GB RAM, Intel UHD 730, Docker 29.10.1) | Packaged app on developer PC, Path5 flight (per RELEASE_PLAN_1.0.md). Clean Windows 11 install waived by owner, not run. | `posEye.Setup.1.0.0.exe`, SHA-256 `521dcc70ae8dd67c9b8cd9961fe2602fe8f5dfd2f4ad762f354171876b22b9a6`. Notes: [RELEASE_NOTES_v1.0.0.md](RELEASE_NOTES_v1.0.0.md). | Published, unsigned, clean install not verified (#13, #15). |
| 1.1.0-beta.1 | none | n/a | Linux source (this milestone). Windows CI not yet run on this branch. | Desktop 101 of 101, Python 435 passed, typecheck and build pass (Linux) | none | In development, not released. |
| 0.1.9 and older | v0.1.0 to v0.1.9 | yes | Windows 10/11 x64 | Per release notes and artifact audits | per `RELEASE_ARTIFACT_AUDIT_v0.1.N.md` | Published as pre-release. Old notes overstated some features; see the release notes. |

Supported hardware: Windows 11 x64 with Docker Desktop and WSL2. Windows 10 and GPU-only processing are not supported claims. GPU runs are not separately qualified.

---

## 2026-12-28, section 3 pass 2 (docs index, dead code, contact, license metadata)

- **Source SHA at start:** `15e1b95` (main after PR #55).
- **Changes:**
  - Removed `extract_frames_simple` from `apps/pipeline/src/pipeline/ffmpeg_wrapper.py`. A repository-wide search finds no caller, test or script that uses it. `get_ffmpeg_path` stays, because one test uses it.
  - `CODE_OF_CONDUCT.md`: replaced `conduct@poseye.local`, a non-functional address, with the GitHub private reporting route. This is the route the mandate asks for. The owner should confirm it.
  - Added `license = "GPL-3.0-only"` to both Python `pyproject.toml` files, matching the root LICENSE and `apps/desktop/package.json`.
  - Added `Docs/README.md` as the canonical documentation index. Pages are grouped by audience and labelled current or historical.
- **Deliberately not done:** moving or merging the release notes, artifact audits and checksum files. GitHub release pages link to them by path, and moving them would break those links. The dated planning pages are labelled rather than merged.
- **Checks:** relative links, 124 in 64 files, 0 broken. Python tests after the changes: 435 passed, 1 skipped, exit 0. The desktop checks were not re-run because no desktop file changed.
- **Dead-code review:** `tagdraft.py` and the `dt-extract` entry point (`pipeline.cli`) are used, so they stay. Desktop TypeScript: the only file with no importer is `vite-env.d.ts`, a type declaration.
- **Standalone scripts with no reference anywhere in the repository:** `scripts/inspect_glb.py`, `scripts/inspect_srt.py`, `scripts/benchmark/volume_check.py`, `scripts/smoke-nodeodm.ps1`, `scripts/test_draco.cjs`, `scripts/test_load_glb.cjs`. These may be manual tools. They are not removed. Owner decision needed.
- **Stale workflows:** only `.github/workflows/ci.yml` exists. It runs on the Windows lane and references scripts that exist.
- **Templates and contribution docs:** issue templates, PR template and the security advisory link are present and current. The fast test lane in `CONTRIBUTING.md` was run: `node --test apps/desktop/tests/docker_startup.test.cjs`, 3 pass.
- **Ignored and tracked files:** `.gitignore` now explicitly allows the two history fixtures. No secret pattern found. Binary fixtures are listed in the inventory.
- **License notices:** `THIRD_PARTY_NOTICES.md` covers FFmpeg (GPL build, source commit), ODM and NodeODM (AGPL, downloaded separately), Electron, Three.js, Python packages and Rasterio. Not verified against upstream license files in this pass.
- **Not done in section 3:** dependency versions and advisories (owned by the "Secure dependencies and builds" thread). Lint (no command exists). Clean-clone build on Windows.

---

## 2026-12-28, section 5 pass 1 (desktop UI audit and Settings hints)

- **Source SHA at start:** `77a4096` (main after PR #57). Branch `claude/project-thread-t96u56`.
- **Environment:** Linux container, root, no GPU, Xvfb `:99`, Electron 45 binary installed by `node node_modules/electron/install.js`, Python 3.13 venv with the pipeline and orchestrator installed in editable mode. Software WebGL (`--use-angle=swiftshader`), so the 3D viewer ran; this is not a GPU result.
- **Audit (real Electron app, screenshots taken in this container):** Projects with the engine not ready, New project, Settings, Logs, and the 3D viewer with a test fixture project (`box_draco.glb` in the app data folder, not a flight). Light and dark themes, 1280x720, 960x600. The viewer toolbar fits at 960 px. The New project quality cards get narrow at 960 px and wrap, but nothing clips. An automated accessible-name check of the five screens found no unnamed buttons, inputs or summaries. The viewer has no page heading (`h1`); the project name is a `strong` element.
- **Change:** Settings now has a one-line explanation under "Frames per second to extract" and "Sharpness threshold". The sharpness text matches `filters.py`: frames with a Laplacian variance below the threshold are dropped.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, desktop tests 100 of 101 pass. The failing test is `draco_decoder.test.cjs` "Genuine Draco Compressed GLB Integration": Electron refuses to run as root without `--no-sandbox`. It is an environment limit of this container, not a code result; it needs a non-root run.
- **Not done:** the Processing, Compare, Map and Export screens were not captured, because they need a completed reconstruction. The Viewer toolbar hasn't been changed.

### Next 3 tasks

1. Capture Processing (queued, running, cancelled, failed) and Compare with fixture jobs, and check their empty and error states against the UX plan in `Docs/DESKTOP_UX_1.0.md`.
2. Give the viewer a page heading, and check keyboard order across the toolbar at 1280 px.
3. Run the Draco test as a non-root user, so the desktop suite is 101 of 101 in this container.

---

## 2026-12-28, FlightProof slice D (measurement eligibility)

- **Source SHA at start:** `75d9e54` (main after PR #65). Branch `claude/project-thread-xfz0nm`.
- **Change:** `orchestrator/eligibility.py` gives each project a status for distance, area and volume (`relative`, `invalid`, `georeferenced-unverified`, `checkpoint-validated`) and the reasons. It is added to the quality report as `measurementEligibility`. Rules and thresholds are in `Docs/QUALITY_REPORT.md`.
- **Choices made here, not yet reviewed by the owner:** 30 checkpoints as the threshold for validation (ASPRS 2023, the same figure the quality report already uses); more than 10% of cameras beyond the drift limit counts as bent; coverage below 50% only limits volumes.
- **Tests:** `apps/orchestrator/tests/test_eligibility.py` (11 cases) and one quality report case. Full Python suites: orchestrator and pipeline, 471 passed, 1 skipped, exit 0 (`python -m pytest apps/orchestrator/tests apps/pipeline/tests`).
- **Not done:** the volume endpoint and the map do not yet refuse or label by this status; no residual outliers or checkpoint spatial spread; no HTML row. Slices A, C and E are not started in this pass.
## 2026-12-28, section 7 height check and section 9 harness (camera heights)

- **Branch:** `claude/project-thread-9q7o5x` from `origin/main` at `75d9e54`.
- **What was added:** `scripts/benchmark/heights/`: `score_heights.py` (solved camera height minus SRT GPS altitude, per run, machine-readable JSON), a dataset manifest format, `manifest-path5-existing.json` (23 saved Path5 solves), unit tests (3, passing), and a README.
- **Results (existing evidence, no engine run):** the scorer recomputes the label of all 23 saved solves from their files, and all 23 agree with their folder names. At 30 frames, default settings gave 2 GOOD of 6 runs, `gps-accuracy 1` gave 3 of 3 GOOD, and the fixed-camera and triangulation options gave 0 of 6 GOOD. Consistency with GPS is not accuracy: no run here has a reference path.
- **Not run:** new engine runs. Path5 (zenodo 17990832) and the reference orbit (zenodo 22787920) cannot be downloaded from this cloud environment, because `zenodo.org` is not on its network allowlist.
- **Engine default:** unchanged. The evidence is still consistency only; the reference-pose check is needed before any default changes.

---

## 2026-12-28, section 5 pass 2 (project CRS in the map header)

- **Source SHA at start:** `77a4096` (main). Branch `claude/project-thread-t96u56-crs`.
- **Data:** a fixture project, not a new reconstruction. `repeat-runs/run-a` (Path5, first 14 s, EPSG:32652) linked into the app's job folder as orthophoto, DSM and DTM. The 3D model is a test box. The fixture is marked georeferenced so the Map tab opens.
- **Audit:** the Map view works with real orthophoto data. The coordinate system was only in the inspector, under "Scale and position". On the map the header said only "Approximate scale from drone GPS", so the CRS and its unit were not visible while working.
- **Change:** the map header adds the project's coordinate system and unit under the scale note (`EPSG:32652, m`). `crsLabel` is a pure helper with tests for an EPSG code, a named system without one, and an unnamed system.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, `node --test tests/crs_label.test.cjs` 2 of 2 pass. Screenshots at 1280 and 960 px, before (`geo-map`) and after (`geo-map-crs`).
- **Not done:** the status bar still shows the coordinate readout without the CRS while hovering, and measurement validity is still described in the inspector only.

---

## 2026-12-28, FlightProof slices C, D and A (part 1)

- **Source SHA at start:** `593c340` (main after PR #67). Branch `claude/project-thread-xfz0nm` and two short-lived branches, all merged.
- **Merged:**
  - **#66, slice D (measurement eligibility):** `orchestrator/eligibility.py` gives distances, areas and volumes one status each (`relative`, `invalid`, `georeferenced-unverified`, `checkpoint-validated`) with reasons. Added to the quality report as `measurementEligibility`. Rules in `Docs/QUALITY_REPORT.md`.
  - **#69, slice C part 1 (offline check):** `python -m orchestrator.verify <folder>` compares each recorded export with the manifest by size and SHA-256. Exit codes 0 (ok), 1 (changed), 2 (unknown). Tests: `test_verify.py`.
  - **#70, slice C part 2 (redacted bundle):** `orchestrator/bundle.py` writes the manifest and the offline check with names, times, coordinate system and sensor labels removed unless kept. `preview()` lists what will go. Tests: `test_bundle.py`.
  - **#71, slice A part 1 (capture warnings):** `pipeline/capture_check.py` gives warnings from measured numbers (short flight, variable frame rate, GPS gap, sharpness share, movement share), each with its threshold. Too few samples gives `unknown`. Tests: `test_capture_check.py`.
- **What the manifest already had (checked, not added):** hashes of video, telemetry, GCP and checkpoint files and of every frame and export; software versions; engine image and the options the engine accepted; frame outcomes and counts; checkpoints kept apart from control points; stage times and resumes.
- **Not done in slice C:** camera alignment residuals are not in the manifest (only the quality report's GPS and height agreement); no readable PDF or HTML evidence report beyond the existing quality report; no app or API endpoint and no consent screen for the bundle.
- **Not done in slice A:** the sample is not yet taken from a real video; no endpoint or app screen; no override with a recorded reason; orientation and flight-discontinuity checks are missing.
- **Not started:** slice E (regression fixtures).
- **Checks:** `python -m pytest apps/orchestrator/tests apps/pipeline/tests`: 505 passed, 1 skipped, exit 0 on the last branch (Linux, CPU only). CI on each PR: Windows Python job and desktop package job green.
- **Regression risks:** the eligibility labels are only shown in the report, so the volume endpoint still accepts volumes that the status withholds. The bundle's redaction works on key names, so a new manifest field with a personal name would not be removed until it is added to the lists in `bundle.py`.

### Next 3 tasks

1. Slice A part 2: take a capped frame sample from a real video, call `capture_check.assess`, and expose it at an endpoint.
2. Slice E: synthetic fixtures with known geometry and telemetry, a no-GPS case, an invalid-altitude case and a repeat-run case, checked against the eligibility and verify rules.
3. Slice C: add camera alignment residuals to the manifest, then decide on the consent screen for the bundle with the desktop thread.
## 2026-12-28, section 5 pass 3 (measurement status and resizable inspector on the map)

- **Source SHA at start:** `fed4644` (main after PR #61). Branch `claude/project-thread-t96u56-workspace`.
- **Data:** the fixture project from `repeat-runs/run-a` (Path5, 14 s, EPSG:32652). It has no checkpoints, so the report must say so. The status below comes from the real `GET /jobs/{id}/quality` response.
- **Change:**
  - The map inspector shows Measurement status first: distance, area and volume, each in plain words (`Model units only`, `Withheld`, `Placed on Earth, not checked`, `Checked for this project`), with the report's first reason. The labels are taken from the report's own statuses (`apps/desktop/src/renderer/utils/eligibility.ts`). Unknown statuses are shown as unknown, not as a claim.
  - The inspector width can be changed by dragging its edge or from the keyboard: arrows move it 16 px, Home and End go to the limits. The width is kept between sessions, between 240 and 520 px (`utils/inspector-width.ts`).
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0. Desktop tests: 125 pass, 1 fail. The failure is the Draco test, which needs a non-root run here. New tests `eligibility_status.test.cjs`: 4 of 4 pass.
- **Real app:** map view at 1280 px shows the status block (`ws-after-1280.png`). A keyboard check in Electron: width 288, two ArrowLeft presses gave 320, End gave 240. Before picture: `geo-map-crs.png`.
- **Not done:** the job panel, keyboard shortcuts beyond the handle, and the measurement status on the 3D view. The Processing and Compare screens are only checked for failed and cancelled jobs (readable), not for running or Compare.

---

## 2026-12-28, FlightProof run 2 (app wiring, alignment, slice E, acceptance trace)

- **PRs:** #82 (flight check and reason before processing; shared record in the Export menu), #83 (alignment in the manifest; synthetic regression fixtures).
- **Acceptance trace (section 6), checked by tests, not yet by hand in the packaged app:**
  - *One output back to its source:* the manifest lists each export by name, size and SHA-256 (`outputs`), and its inputs (`inputs.video`, `inputs.telemetry`), settings, engine options and software versions. `test_verify.py` and `test_flightproof_regressions.py` cover the record matching the files.
  - *A changed file is detected:* `python -m orchestrator.verify` reports `modified` with the reason, and exits 1 (`test_a_repeat_run_with_an_output_changed_later_is_detected`).
  - *No-GPS input is relative:* `eligibility.assess(georeferenced=False)` gives `relative` for distance, area and volume (`test_no_gps_input_is_relative_whatever_the_checks_say`).
  - *Invalid measurement withholds values:* a known camera-height tilt gives `invalid` for every kind, and the regular check finds the tilt within 0.005 m/m (`test_known_tilt_is_found_and_withholds_every_metric_value`).
- **Not verified in the real app:** the flight check on the New project page, the reason field, and the Export menu's shared record. These were type-checked and built, not run in Electron. The release-qualification recipe needs the packaged app and a display, which this container did not run in this pass.
- **Not done:** licensed real clips with independent checkpoints (no licence or consent recorded yet); the 3D view and the map inspector were not touched; the consent screen is a checklist in the Export menu, not a separate screen.
- **Checks:** `python -m pytest apps/orchestrator/tests apps/pipeline/tests`: 536 passed, 1 skipped, exit 0. Desktop: `tsc --noEmit` exit 0 and `vite build` exit 0 on `claude/capture-in-app`.

### Next 3 tasks

1. Run the packaged or Electron app with the stand-in engine and record the flight check, the reason and the shared record in screenshots.
2. Add a licensed real clip with independent checkpoints to the benchmark set, once its licence and consent are recorded in `scripts/benchmark`.
3. Decide with the desktop thread whether the shared record needs its own screen or stays in the Export menu.
## 2026-12-28, section 5 pass 4 (Compare legends, 3D measurement status, I and M shortcuts)

- **Source SHA at start:** the workspace branch after PR #74 (`claude/project-thread-t96u56-workspace`). Branch `claude/project-thread-t96u56-workspace-2`.
- **Compare:** the Earlier and Later panels had no height scale. They now show the same height legend as the map view, with each project's own range. The two ranges are not the same, so the panels are not compared by colour alone. The legend says so by showing each range. Checked on `repeat-runs` run a and run b, 1280 px (`compare-legend-1280.png`).
- **3D view:** Measurement status (from the quality report) now opens the 3D inspector too.
- **Shortcuts:** `I` shows or hides the inspector; `M` switches to the map when the project has a position on Earth. Both are ignored while typing and with Ctrl, Alt or Meta. `R` and the map tool keys are unchanged. The 3D status bar names `I`. Test: `viewer_shortcuts.test.cjs`, 4 of 4 pass. In Electron, `I` hid and showed the inspector (true, false, true).
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, desktop tests 129 pass, 1 fails (Draco, root only).
- **Not done:** a job panel. The 3D inspector already has a Processing section (Frames used, Quality, Time taken, Finished), and the Processing page covers the failed, cancelled and running states. Neither was changed in this pass, so the job panel gap stays open.

---

## 2026-12-28, section 5 verification (contrast, focus order, WebGL off, reduced motion)

Checked in the real app (Electron, 1280 px, fixture projects). Records are in `/mnt/project-files/desktop-workspace/a11y-verify/`.

- **Contrast, text:** measured from rendered colours (computed colour blended over the real background), WCAG 4.5:1 for body text, 3:1 for large text. Light: projects 5.12, settings 6.96, viewer 3D 5.12, viewer map 5.12, Compare 6.96 (minimum ratio per screen). Dark: projects 5.66, settings 7.72, viewer 3D 5.91, viewer map 5.91, Compare 8.39. No failures. Text inside disabled controls is exempt under WCAG 1.4.3 and was left out of the count. One example is the disabled "Not generated" reason in the Export menu, which Chromium dims to 50% opacity. Not measured: the open Export menu, dialogs, and non-text UI contrast (input borders, focus rings against their backgrounds).
- **Focus order, viewer 3D:** Projects, 3D, Map, Compare, Orbit, Measure, Fit, Wireframe, Inspector, Export, Resize the inspector, layer checkboxes, Save this view, Run again and compare. Order follows the visual layout. Fine.
- **Focus order, viewer map:** Projects, 3D, Map, Compare, Select, Note, Line, Area, Fit, Inspector, Export, map (named application), Zoom in, Zoom out, Resize the inspector, layer checkboxes. Fine.
- **Focus order, Compare:** Back to project, Later project, Change shown from, Same colour range, Show volumes, then each of the three maps with its zoom buttons. **Fault found:** the three map containers took focus with no name. Fixed: each is now `role="application"` with a label ("Earlier map…", "Later map…", "Change map…"), as the viewer's map already was.
- **WebGL disabled** (`--disable-webgl2 --disable-software-rasterizer --disable-gpu`; `webglContext` reads false): the viewer shows "The model could not be shown … 3D graphics are not available on this computer … (Error creating WebGL context.)", with "Try again" and "You can still export the files." Measurement status and layers still appear. Fine. Note: `--disable-webgl` alone did not switch WebGL off in Electron here.
- **Reduced motion** (`emulateMedia` reducedMotion reduce): the media query matches, no element on the viewer has an animation, and no element has a transition. The unknown-progress slide on the Processing page is covered by the existing rule in `components.css`; not re-run on that page in this pass.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0 on the Compare change, desktop tests as before (Draco fails only as root).

---

## 2026-12-28, section 5 pass 7 (remaining list: running notice, heading, WebGL release)

- **Running projects in the Viewer and Compare headers:** the running and queued projects check moved to `hooks/useRunningJobs.ts`, shared by the sidebar and the two screens that have no sidebar. The header shows one short notice, "Live check: Reconstruct 57%" for one running project or "N projects running" for more, and links to its Processing page. Checked in Electron with a real running job from the stand-in engine (`scripts/smoke-resume.cjs`), 1280 px: `section5-final-viewer-running-1280.png`, `section5-final-compare-running-1280.png`.
- **Heading:** the viewer project name is now an `h1` (it was a `strong`), styled to look the same. The page had no heading before.
- **3D memory:** leaving the 3D view now calls `forceContextLoss()` after `renderer.dispose()`, so the WebGL context is freed at once. Browsers allow only a few contexts per page. The lifecycle test mock gained the method; no assertion changed.
- **Checked, fine as is:** empty state on the projects page (has a New project button); WebGL failure falls back to a message with "Try again" and export still offered; reduced motion is honoured in `globals.css` and `components.css`; focus rings use `:focus-visible` in `globals.css`.
- **Not measured:** colour contrast was reviewed from token values, not with a contrast tool. Focus order across the viewer toolbar at 1280 px was not checked key by key.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, desktop tests 140 pass, 1 fails (Draco, root only).

---

## 2026-12-28, section 5 pass 6 (Compare uses one colour range by default)

- **Change:** Compare draws the Earlier and Later surfaces with one shared height range by default, so one colour means one height on both sides. A checkbox, "Same colour range on both sides", turns it off to show each project's own range. The legends show the range in use.
- **Real data:** run a and run b (`repeat-runs`), 1280 px. The shared legend reads 100.3 m to 116.7 m on both sides (`compare-shared-1280.png`). Before (separate ranges, 100.3–116.4 m and 100.6–116.7 m) is in `compare-legend-1280.png`.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, `node --test tests/compare_range.test.cjs` 2 of 2 pass.

---

## 2026-12-28, section 5 pass 5 (running projects in the sidebar, shared Compare range helper)

- **Sidebar:** running and queued projects appear in the sidebar on the main screens, with stage and percent, and link to their Processing page. The list checks `/jobs` every 4 seconds and shows nothing when no project is running. Finished, failed, cancelled and interrupted projects are not listed (`utils/active-jobs.ts`, tested).
- **Limit found:** a project left running when posEye closes is reconciled to Interrupted on start (`fixture running run` in the Projects list), which is correct. So the live indicator could not be shown with a real running job in this container, which has no engine. Its logic is covered by tests; the live display is not verified.
- **Shared colour range:** `utils/height-range.ts` returns one range for both surfaces by default, or each project's own range when the option is off. Compare's Compare-page wiring follows once PR #78 is on main, because both change the same file.
- **Checks:** `tsc --noEmit` exit 0, `vite build` exit 0, `node --test tests/shared_ranges.test.cjs` 4 of 4 pass.
- **Viewer and Compare screens:** they have no sidebar, so the indicator is not shown there. Adding it to their header is the next step.

---

## 2026-12-28, section 8 step 1: engine adapter contract (no behaviour change)

- **Base:** main at 0037352. Baseline `pytest apps/pipeline apps/orchestrator` for the orchestrator: 516 passed, 1 skipped before this change (Python 3.13, Linux, no GPU).
- **Change:** `apps/orchestrator/src/orchestrator/engine.py` names the operations posEye needs from a processing engine (capabilities, health, submit, status, output lines, wait, cancel, fetch output) as `ProcessingEngine`. `NodeODMEngine` implements it by delegating each call to the existing `NodeODMClient`, so requests and errors are unchanged.
- **Not changed yet:** `jobs.py`, `system.py` and `main.py` still construct `NodeODMClient` directly. Their tests patch `jobs_mod.NodeODMClient`, so switching them to the adapter is a separate step that changes those patch targets.
- **Tests:** `tests/test_engine_contract.py` runs the same contract checks against `NodeODMEngine` (mocked NodeODM HTTP, including an unknown task answered with HTTP 200 and an error body) and against an in-memory fake engine. 24 passed.
- **Not verified:** a real NodeODM container run through the adapter. The mock covers the routes used; the real engine was not started in this step.
- **Next:** the command line (`dt-nodeodm`, currently a single-folder upload helper), then scaling.

## 2026-12-28, section 8 step 2: command line (`posEye-cli`)

- **Change:** `apps/orchestrator/src/orchestrator/cli.py` with `run` and `status` subcommands. It uses `JobStore` directly, the same pipeline as the API and the app. Exit codes and JSON status are in `Docs/COMMAND_LINE.md`. The CLI reads the version from package metadata instead of importing `orchestrator.main`, because importing main creates the app's job store as a side effect.
- **Preflight:** same disk (5 GB) and memory (2 GB) thresholds as the app. A test checks they match `orchestrator.main`.
- **Tests:** `tests/test_cli.py` (7). Argument errors, not-found, refusal, preflight match, and two end-to-end runs with real ffmpeg and a stubbed engine: one reaches `ready` with JSON that `status` agrees with; one engine failure exits 1 with `stage: error`.
- **Checks:** `pytest apps/orchestrator` 547 passed, 1 skipped. `posEye-cli --help` and a missing-video run exit 2.
- **Known risk:** a JobStore marks unfinished projects in its folder as interrupted on start. The CLI's help and `Docs/COMMAND_LINE.md` warn against sharing the app's folder. No lock prevents it yet.
- **Not verified:** a real NodeODM run from the CLI; packaged Windows build of the CLI.

## 2026-12-28, section 8 step 3: one writer per projects folder, adapter in the app, real-engine CLI check

- **Lock:** `orchestrator/projects_lock.py` takes an OS-held exclusive lock (`fcntl.flock` on POSIX, `msvcrt.locking` on Windows) on `<projects>/.posEye.lock`. The holder record (name, pid, start time) sits beyond byte 0 and is only for the message. A crashed holder releases it; tested by killing a child that holds the lock. The app takes it before its job store reconciles the folder; `run` takes it too. A second holder gets a message naming the first.
- **Read-only status:** `JobStore(readonly=True)` never reconciles, persists or retries cancels. Tested: a project at `reconstructing` stays so and `job.json` is byte-identical; a writable store does mark it `interrupted`, which is why writers must lock. `status` reports `folderInUse` without writing the holder record.
- **Adapter in the app:** `jobs.py` calls `engine_for_url(...)` and the `ProcessingEngine` methods; no `NodeODMClient` left in it. `system.py` still uses the client for the health probe. Test fakes renamed to the contract's method names and their patch target is now `engine_for_url`. Test assertions unchanged; one fake attribute that clashed with the `status` method was renamed to `task_state`. Suite: 555 passed, 1 skipped.
- **Real engine, this container:** dockerd started; `opendronemap/nodeodm:3.6.2` (digest `sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720`), 4 cores, 15 GB. Input: a 40 s synthetic 1280x720 clip (ffmpeg `mandelbrot`, not real footage; no GPS, so relative mode). Results:
  - `run --preset low --json`: exit 0, stage ready, 25 frames, model written. Project `e121d96ba52d`.
  - Ctrl+C at `reconstructing 0%` (4 s in): exit 1, stage `cancelled`, `errorCode` `CANCELLED`. The engine task reached code 50 (cancelled).
  - Exit codes: 4 (status, not found), 2 (missing video), 5 (folder held; message names the holder). `status` while held: exit 1 for a cancelled project, `folderInUse` true; after release, false.
- **Not verified:** real footage with GPS; the Electron app with the lock (the app's backend only imports and starts the lock in tests); Windows lock behaviour.

## 2026-12-28, section 8 step 4: scaling profile (no change made)

Measured on this container (4 cores, 15 GB, no GPU), branch `claude/project-thread-elthd7-cli`.

| Run | Input | Frames kept | Wall | Our stages | Engine (NodeODM 3.6.2) | Peak RSS (posEye process) |
|---|---|---|---|---|---|---|
| A: real engine, CLI | 40 s, 1280x720, synthetic | 25 | 57.6 s | extract 1.7 s, filter 1.2 s, geotag 0.1 s, upload 0.3 s, convert 1.9 s | reconstruct 51.5 s, post 0.1 s | 436 MB |
| B: our pipeline, stub engine | 300 s, 1280x720, synthetic | 321 (of about 900 sampled at 3 fps) | 22.0 s | extract 10.6 s, filter 10.3 s, geotag 0.5 s | not run (stub) | 203 MB |

Engine memory in run A peaked near 0.8 GiB of 15.7 GiB, with the container CPU near 100%.

**Where the time goes:** reconstruction inside NodeODM is by far the largest cost. Our stages scale with clip length, at about 1 s per 30 s of video for extraction and filtering each, and our process stayed at 200 to 440 MB.

**Decision: no scaling change.** The numbers do not justify one. Our stages are a few percent of a real run, and memory is far below the 2 GB preflight limit, so bounded decoding, thumbnails or an intermediate cache would add complexity without a measured gain. If a user needs it, the next measurement is a 30 to 60 minute clip on this box, to see whether extraction and filtering stay linear and whether the engine's memory grows.

**Not measured:** GLB size and conversion time on large meshes (the stub makes a one-triangle mesh); the packaged Windows build; the queue with two jobs.

## 2026-12-28, section 8: real Electron app with the lock, and a 4K profile

**Electron (Linux, xvfb, the real app from `apps/desktop`):**

| Scenario | Result |
|---|---|
| Normal start, clean close | Backend healthy in about 1 s; the lock is released after close. |
| Backend SIGKILLed, then app SIGKILLed, then restart | New backend starts; health 200. |
| App window SIGKILLed, backend orphaned, relaunch | On Linux the port reclaim does nothing (`killProcessOnPort` is Windows-only). The app shows "Port 8765 remains occupied … close the process using port 8765". On Windows the existing reclaim stops a verified posEye backend. |
| Second app instance while the first runs | The second instance quits (single-instance lock). One backend remains; the first app is unaffected. |
| App started while `posEye-cli run` holds the folder | The backend prints "posEye cannot start: The projects folder … is in use by posEye-cli run <pid> … Close that program and try again." The app shows it as the startup error. |

Fixes from these runs: the backend's refusal line is passed to the startup error, and a restart waits up to 5 s for a previous backend that is still exiting.

**4K profile, the full Path5 clip** (Zenodo 17990832, `Path5.mp4` 827 MB, 3840x2160 H.264, 30000/1001 fps, 64 s, 1919 frames; telemetry `Path5.srt`). Stand-in engine, this container (4 vCPU, 15 GB):

| fps | Frames kept | Wall | Extract | Filter | Peak RSS | Project folder |
|---|---|---|---|---|---|---|
| 3 | 166 | 64.3 s | 43.7 s | 19.1 s | 318 MB | 287 MB |
| 10 | 187 | 110.6 s | 51.1 s | 57.7 s | 320 MB | 323 MB |

Memory stayed flat, so the frame count does not raise memory here. Disk is the concern: kept frames take about 1.7 MB each in the project folder, and the preflight only requires 5 GB free. A 30-minute 4K clip at 3 fps would keep about 4,700 frames, roughly 8 GB, before the engine's own copy. The preflight does not estimate this. **Not changed:** a fix needs a size estimate from duration and fps, which is a product decision. Recommended as the next step.

**Not measured:** a real engine run on 4K (the stand-in was used); clips longer than 64 s; the packaged Windows build.

## 2026-12-28, section 8: approximate disk estimate before a project runs (stacked on #120)

- **Module:** `orchestrator/disk_estimate.py`. Peak bytes = sampled frames (duration × fps, all counted as kept) × (2 × frame size + 2 × output size) + 50 MB. Frame size is 0.21 MB per megapixel (4K JPEG measured at 1.73 MB, 287 MB for 166 frames). Output size is 5 MB per frame (Path5 14 s repeat run: DSM, DTM and orthophoto about 150 MB for 30 frames).
- **Why twice:** frames exist in our folder and in the engine's task copy; outputs exist in the engine's archive and our unpacked copy. Measured: our folder has no frames after a finished run.
- **Verdicts:** refuse under the 5 GB floor (as before); refuse when free space is under half the estimate; warn when it is under the estimate, and the run goes on; say nothing otherwise. The estimate is labelled approximate in every message.
- **Wiring:** `posEye-cli run` (refuse exit 3, warning on stderr) and the app's project start (refuse as 507 with the message, warning in the app log). A video that cannot be probed gives neither, so nothing is guessed. The app's UI does not yet show the warning; it is only in the app log.
- **Known over-estimate:** all sampled frames are counted as kept. Measured keep rates were 71 percent (14 s repeat run, 3 fps) to 86 percent (Path5 4K, 3 fps), and 29 percent at 10 fps.
- **Not measured:** outputs for low and medium presets (the same 5 MB per frame is used for all presets); large-area outputs; a real engine run that fills the disk.
- **Tests:** `tests/test_disk_estimate.py` (9): calibration sanity against the measured Path5 run, monotonic in length, fps and picture size, refusal of unknown inputs, floor, refuse and warn thresholds, a real clip probed, and the CLI exit 3.

### Follow-up: the estimate on the New project screen

- **Refusal now uses the low end.** The estimate gives two figures: the high end (every sampled frame kept) and the low end (29 percent of frames kept, the lowest keep rate measured). The run is refused only when free space is below the low end, so an ordinary video that fits after filtering is not refused. Free space between the low and high ends is a warning, and the run can go on. The 5 GB floor is unchanged.
- **Endpoint:** `POST /probe/disk` (authenticated) takes `videoPath` and `fps`, and returns the low and high estimates, free space, the verdict and a plain message. It returns `estimate: null` when the video cannot be probed.
- **Screen:** New project shows a "Disk space" section in the Before you start panel, with the estimate range, free space on the projects drive, the warning or the refusal in plain words, and says the estimate is approximate. It refreshes when the video or the frame rate changes. Start is disabled on a refusal; the backend still refuses too.
- **Checked in the real Electron app** (Linux, Xvfb, Playwright, dev server; free space 52.8 GB):

| Clip | Estimate | Result on screen |
|---|---|---|
| Path5 4K, 64 s, 3 fps | 0.8 to 2.6 GB | No warning; the approximate note only |
| 4K black, 1 h, 3 fps | 41 to 142 GB | Warning: may need up to 142 GB, you can go on |
| 4K black, 2 h, 3 fps | 83 to 284 GB | Refused in plain words: needs about 83 to 284 GB, only 52.8 GB free |

  Start processing stayed disabled in all three runs because this container's Docker engine is not running ("Starting Docker" is red), so the Start path itself was not exercised here.
- **Tests:** orchestrator suite 576 passed, 1 skipped; `test_disk_estimate.py` 16 passed. Desktop `tsc --noEmit` and `vite build` pass. `node tests/run.cjs` has one failure, the Draco test, which runs Electron as root without `--no-sandbox`; it is outside this change.
