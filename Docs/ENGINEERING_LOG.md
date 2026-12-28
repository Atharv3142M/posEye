# posEye engineering execution log

This is the single living log for engineering work. Add an entry for each milestone. Do not write a new report for each small change. The release matrix is at the end of this file. The 1.0 release record stays in [RELEASE_PLAN_1.0.md](RELEASE_PLAN_1.0.md). The repository inventory is in [REPOSITORY_INVENTORY_2026-12-28.md](REPOSITORY_INVENTORY_2026-12-28.md).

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
