# posEye v0.1.9 — Release Baseline Audit (P0)

**Date:** 2026-12-18
**Scope:** Reconcile `README.md`, `AGENTS.md`, `Docs/CURRENT_STATE.md`, `Docs/IMPLEMENTATION_STATUS.md`, `Docs/MVP-GAP-ANALYSIS.md` and `Docs/RELEASE_ARTIFACT_AUDIT_v0.1.9.md` against the code on `main` at `743bedd`, and decide whether the P1 GCP/checkpoint import slice can be built on the pinned engine.
**Method:** Code reading plus automated checks in a Linux container. Nothing here was run on Windows, Docker, a GPU, a clean machine or real flight data.

Status legend: **Implemented** (present in code and exercised by a test or a direct read), **Partial** (present but narrower than the doc claims), **Not implemented** (claimed or implied, absent in code).

---

## 1. Checks actually run

| Command | Result |
|---|---|
| `python -m pytest -q` (repo root, Python 3.13) | **82 passed, 1 skipped.** Skip: `test_convert.py:152`, fixture `results/test7.glb` is not in the repo. Docs say "83 passed". |
| `cd apps/desktop && npm test` | **33 tests, 31 passed, 2 failed.** Both failures are environmental: Electron refuses to run as root without `--no-sandbox` (Draco integration test) and there is no Docker daemon (pull timeout test). Docs say "35 passed". |
| `npx tsc --noEmit` | 0 errors. |
| `npm run build` | Succeeds (one >500 kB chunk warning). |

Not run: `electron-builder`, PyInstaller build, installer, Docker/NodeODM, GPU, clean Windows VM, real drone video.

---

## 2. Claim reconciliation

| Claim (where) | Status | Evidence |
|---|---|---|
| 11-stage progress HUD (AGENTS, MVP gap) | Implemented | `apps/desktop/src/renderer/pages/Processing.tsx` lines 11–21 list 11 stages. |
| Pinned NodeODM `3.6.2` / `3.6.2-gpu` (README, release notes) | Implemented in the app | `electron/main.cjs:532-533`, `electron/nodeodm_plan.cjs:4-5`, `tests/gpu_detection.test.cjs`. |
| Offline `nodeodm.tar` satisfies the pin (README, installer README) | **Was broken, fixed in this PR** | `scripts/export-nodeodm.ps1` pulled and saved untagged `opendronemap/nodeodm` (= `latest`), but `loadOfflineTar` only runs for `PINNED_CPU_IMAGE` and the app then expects the `3.6.2` tag. `docker-compose.yml` also used `:latest`. Both now pin `3.6.2`. |
| "Accuracy Engine: rigorous parsing of ODM residuals … Verified" (IMPLEMENTATION_STATUS) | **Partial — does not match ODM 3.6.2 output** | `accuracy.py:parse_odm_accuracy` expects `stats.json["gcp_errors"]` to be a *list* of per-point records with `is_checkpoint`/role. In the pinned stack, OpenSfM (`c532843`, `opensfm/stats.py:220-287`) writes `gcp_errors` as an *aggregate dict* (from `_gps_gcp_errors_stats`), and per-point residuals go to `opensfm/stats/ground_control_points.json` and `odm_georeferencing/ground_control_points.geojson` (properties `id`, `observations`, `error` as an `[x, y, z]` list; `error_x/y/z` and `observations_count` are only in the `.gpkg`; no role field). Against real 3.6.2 output the parser returned `{}`. *Fixed by P1a: the parser now reads the GeoJSON first; see `tests/fixtures/odm_3.6.2/SOURCE.md`.* The test named "actual ODM stats.json schema" (`test_accuracy.py:184`) uses a synthetic schema. Today this is harmless only because no GCP file is ever sent. |
| Hardware planning: "max-concurrency = min(cores-1, 8)", container memory limits, swap buffers, `--feature-extract-gpu` (CURRENT_STATE §3, IMPLEMENTATION_STATUS) | **Not implemented as described** | `nodeodm_plan.cjs:buildDockerRunArgs` sets name, label, restart, port, `--gpus all`/`--runtime nvidia` only; no CPU or memory limits. `presets.py:56` states `feature-extract-gpu` does not exist in ODM 3.6.2 and ignores `use_gpu`. Preset selection (`detect_preset`) is by RAM/core count only. |
| "Point cloud & orthophoto viewers not implemented; tabs are export-only" (release audit, IMPLEMENTATION_STATUS) | Partial (more exists than documented, with a disclosure gap) | `ThreeViewer.tsx:651` renders a "Point preview" from `cloud.json`, which `preview.py:cloud_preview` samples from **OBJ mesh vertices**, not the LAZ. The layer badge reads "LAZ on disk", which implies the preview is the LAZ. `ThreeViewer.tsx:607` drapes `orthophoto.jpg` on a plane stretched to the mesh bounding box, not placed by the GeoTIFF geotransform. Both are visual aids, not spatially referenced views. |
| `verticalDatum: "WGS84_ellipsoidal"` whenever a CRS is found (`jobs.py:165`) | Unverified claim | Hard-coded. EXIF altitude is written as AMSL from SRT (`GEOREFERENCING_AND_ACCURACY.md` §2), so the stated datum is not derived from the data. Should be "unknown" unless established. |
| `checkpointValidationStatus: "unvalidated"` (`jobs.py:168`) | Implemented (honest) | Always unvalidated; there is no checkpoint input. |
| Distance measurement with scale disclosure | Implemented | `MeasurementTools.tsx`, `Viewer.tsx`; model-units vs metres per `is_georeferenced`. |
| Exports: GLB, LAZ, GeoTIFF, PDF, PNG screenshot | Implemented | `main.py:821-867` asset routes; PDF is ODM's own `report.pdf`, not a posEye-generated report. |
| "Zero gaps remaining", "17 passed", installer `0.1.0` (MVP-GAP-ANALYSIS) | Stale | Dated 2026-10-29 for v0.1.0. Marked superseded in this PR. |
| Test counts "83 / 35" (README, AGENTS, TESTING, CONTRIBUTING, IMPLEMENTATION_STATUS) | Stale | See §1. Updated where stated. |
| Clean-machine install, real-flight validation, code signing | Not done | Already disclosed in `RELEASE_ARTIFACT_AUDIT_v0.1.9.md` §3; still open release gates. |

---

## 3. P1 GCP/checkpoint slice: engine contract and blocker

The repo pins `opendronemap/nodeodm:3.6.2` but contains nothing about how that engine accepts GCPs. I read the upstream sources at the pinned tags (NodeODM `v3.6.2`, whose Dockerfile is `FROM opendronemap/odm:3.6.2`, and ODM `v3.6.2` with its pinned OpenSfM commit). The contract is:

1. **Transport.** Any `*.txt` uploaded with the images (other than `geo.txt` / `image_groups.txt`) is moved to the task's `gcp/` folder and the first one is passed as `--gcp` (NodeODM `libs/taskNew.js:369-376`, `libs/Task.js:80-93, 554-555`). posEye's multi-part upload in `nodeodm.py` could carry it with no API change.
2. **File format.** First line is `EPSG:<code>` or a proj string; each following line is `geo_x geo_y geo_z im_x im_y image_name [gcp_name] [extras]` (ODM `opendm/config.py:579-590`, `opendm/gcp.py`). **Every line is an image observation:** pixel coordinates of the marker in a named image. ODM warns below 3 observations per point and below 3 points, but still processes.
3. **No checkpoint role.** ODM 3.6.2 treats every line in the file as control (`bundle_use_gcp: yes`, `opendm/osfm.py:337-344`). There is no flag for an independent checkpoint. Residuals reported afterwards are control-fit residuals only.

**Why this blocks the slice as planned.** A surveyed point list (ID, X, Y, Z) is not enough. Each point needs pixel observations in posEye's *extracted frame filenames*, which exist only after extraction and filtering. So a usable import needs a frame-tagging step (pick the frames where each marker is visible and click it), which posEye does not have. And independent checkpoints need posEye to withhold them from the GCP file and compute their error itself from tagged observations and the reconstructed cameras, because the engine will not do it. Neither is a small vertical slice, and shipping "GCP import" without them would either fail in ODM or report control fit as accuracy. That conflicts with the roadmap's acceptance rules.

**Recommendation for P1, in order:**
1. ~~Fix `parse_odm_accuracy` to read `odm_georeferencing/ground_control_points.geojson` as **control residuals**, labelled as such.~~ **Done (P1a).** The fixture was built from the upstream writer source, not captured from a real run. *Replaced by a real 3.6.2 capture in P1b.*
2. ~~Decide the observation workflow: an in-app frame tagger, or accept an externally prepared `gcp_list.txt` produced after posEye exposes its extracted frames (an "extract, then pause for GCPs" job state).~~ **Done (P1b): external `gcp_list.txt` after an opt-in `awaiting_gcp` pause.** Live-checked on 2026-12-18 with NodeODM 3.6.2 and a public RTK-surveyed still-image dataset (not video); see `apps/orchestrator/tests/fixtures/odm_3.6.2/SOURCE.md`.
3. Only then add checkpoint support: keep checkpoints out of the file sent to ODM, triangulate them from tagged observations against `opensfm/reconstruction.json`, and report them separately.

---

## 4. Release blockers found

1. **Offline NodeODM archive was the wrong image** (fixed in this PR): see §2.
2. **Docs overstate hardware planning and the accuracy engine** (corrected in this PR): see §2.
3. **Clean-machine install and real-flight run** remain unverified. They need a Windows VM and a real video + SRT, which this audit could not do.
