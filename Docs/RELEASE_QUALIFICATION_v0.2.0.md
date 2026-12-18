# posEye 0.2.0 — Field Beta Release Qualification

**Date:** 2026-12-18
**Branch / commit under test:** `claude/project-thread-12ozwj`, built from `main` at `0857612` (PR #9 and PR #10 merged) plus the 0.2.0 version bump `3bda193`.
**Recommendation:** **Conditional go** for a 0.2.0 field beta to named testers. Tag the release candidate only after the clean-Windows checklist in §6 passes once on a real machine. **No-go** for a public release until then.

Why conditional: every step of both workflows after "the app is installed and Docker is running" was run for real against NodeODM 3.6.2 and passed. What was **not** run is the packaged Windows app on a clean machine, and no genuine drone video + SRT was available. Those are the two things a field beta exists to find out, but the first must pass once before handing the installer to anyone.

---

## 1. What was already verified before this qualification

| Item | Evidence |
|---|---|
| NodeODM 3.6.2 GCP contract (file format, transport, no checkpoint role) | `Docs/BASELINE_AUDIT_v0.1.9.md` §3, read from the upstream sources at the pinned tags |
| Pause for GCPs → restart → validate → submit → ODM → control residuals → GLB | PR #9 live run, `apps/orchestrator/tests/fixtures/odm_3.6.2/SOURCE.md`. Used **staged stills**, not video: frame extraction was bypassed. |
| In-app tagger exports a valid `gcp_list.txt` (export only, drafts in memory) | PR #10, unit tests and UI screenshots |

## 2. Installer build

| Item | Value |
|---|---|
| Process | The repo's CI (`.github/workflows/ci.yml`), the same steps as `Docs/RELEASE_PROCEDURE.md` §2: PyInstaller orchestrator, FFmpeg provisioning, `npm ci`, `npm test`, `tsc --noEmit`, `vite build`, `electron-builder --win nsis` |
| Run | [Actions run 50390849119](https://github.com/Atharv3142M/posEye/actions/runs/50390849119) on PR #11, commit `3bda193` |
| Build host | GitHub `windows-latest`: Windows Server 2025, image `windows-2025-vs2026` 20261213.340.1 |
| Artifact | `posEye.Setup.0.2.0.exe`, 196,928,410 bytes, artifact `posEye-Windows-Installer-v0.2.0` |
| SHA-256 | `8D0B823024D0B201ADC7B8BF2176C0AEC2A8C6CAB7A29FFEB8E086F00A683A8C` |
| Tests on the build host | Python 145 passed, 1 skipped (missing `results/test7.glb` fixture). Desktop 48/48 passed. `tsc` clean. |
| Signing | No certificate is configured in CI, so the installer is **unsigned**. Windows SmartScreen will warn. Acceptable for a named-tester beta with the checksum above; not for public release. |

The SHA-256 above is for the commit `3bda193` build. Each push to the PR rebuilds, so re-read the hash from the latest run's "Verify Installer Artifact" step before handing out an installer.

Not verified here: the artifact's PE metadata, embedded `resources\ffmpeg.exe` / `posEye.Orchestrator.exe`, and the uninstaller. The artifact download host is outside this environment's network allowlist. These are in §6.

## 3. Test environment actually used

There was **no clean Windows x64 machine** in reach. Both scenarios therefore ran on Linux with the real components, everything except the Electron shell and the Windows binaries:

| Component | What ran |
|---|---|
| Orchestrator | `python -m orchestrator` from this branch (reports 0.2.0), real HTTP API, `DT_API_TOKEN` set |
| Renderer | This branch's built `dist/` (Vite preview) in headless Chromium via Playwright. Only the Electron bridge (`window.dt`) was stubbed, with the API base and token. |
| Engine | `opendronemap/nodeodm:3.6.2` (`sha256:fcd99eb2…f56720`), CPU, 4 cores, 16 GB RAM, Docker 29.9.3 |
| FFmpeg | 6.1.1 (Ubuntu) |
| "Reopen the app" | Orchestrator process killed and restarted; jobs reloaded from `job.json` |

## 4. Dataset provenance

No openly licensed drone **video** with matching SRT and surveyed targets was reachable (public candidates live on Zenodo/Dryad/Hugging Face, outside this environment's network allowlist). The stand-in:

- **Source:** [OpenDroneMap/odm_data_helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht) @ `eece33e9`, GPL-3.0. Autel EVO II Pro RTK nadir stills, GCPs surveyed with an Emlid Reach RS2 (stated 1–2 cm). Images `MAX_0020`–`MAX_0062` (43).
- **Video:** `scripts/qualification/build_video.py` holds each still for 1 s, scales to 2736x1824, 30 fps H.264 (43.0 s, 1,291 frames).
- **SRT:** one DJI-style cue per still with that still's own EXIF latitude, longitude, absolute altitude and capture time.
- **GCP marks:** the dataset's own `GCP/gcp_list.txt` pixel marks, mapped to posEye's extracted frame names by image content (`map_gcps.py`, all 43 frames matched unambiguously) and scaled by 0.5.

What this does and does not test: it exercises posEye's real video probe, FFmpeg extraction, blur filter, dHash dedup, SRT parsing and EXIF injection. It does **not** test motion blur, rolling shutter, video compression of a real flight, or a real DJI SRT's quirks.

## 5. Results

### Scenario 1 — standard workflow: PASS (except packaged install, §6)

| Step | Result |
|---|---|
| Import video + SRT, preset `low` | Probe 2736x1824, 30 fps, 43.03 s |
| Extraction | 129 raw frames → 43 retained (0 blur, 86 duplicates dropped), **43/43 geotagged** from the SRT |
| Reconstruction | NodeODM 3.6.2, 700 s; output CRS `+proj=utm +zone=33 +datum=WGS84` |
| Reopen | Orchestrator restarted; job reloaded as `ready` with all metadata |
| Inspect | Viewer loads the mesh: 172,396 vertices, 224,743 triangles, 104.6 x 143.1 x 36.4 m; "Metric (Consumer GNSS) · 43 geotags" (screenshot `qualification_v0.2.0/viewer_standard.jpg`) |
| Export | `model.glb` 95.8 MB, `model.laz` 11.7 MB (LASF), `orthophoto.tif` 13.8 MB (GeoTIFF 2038x2723), `report.pdf` 5 pages, `all.zip` 190 MB. `dsm.tif` 404: no DEM at the `low` preset, and the viewer says "Not generated". |

### Scenario 2 — GCP workflow: PASS (except packaged install, §6)

| Step | Result |
|---|---|
| Import with "pause for GCPs" | Paused in `awaiting_gcp`, 43 frames staged and hashed |
| Reopen | Orchestrator restarted twice while paused; job stayed `awaiting_gcp`, manifest re-hashed |
| Tag | In the real tagger UI: CRS `EPSG:4326`, 5 surveyed points typed in, 17 marks **clicked** on their frames (screenshot `qualification_v0.2.0/tagger_marked.jpg`). Clicks landed within 2.2 px of the dataset marks at the 1x display scale. |
| Export | Tagger wrote `gcp_tagger/gcp_list.txt` (`qualification_v0.2.0/gcp_list_tagger_export.txt`), validator OK, 1 warning (gcp3 in 2 frames) |
| Submit | "Validate and continue" with the exported path; SHA-256 `075205ab…76cb87` recorded on the job |
| Engine | ODM logged `17 GCP points will be used for georeferencing`, `Generated coords file from GCP: WGS84 UTM 33N`, `bundle_use_gcp: yes`, `bundle_use_gps: no` |
| Result | `metricScaleStatus: gcp_control`, `accuracyKind: control_residuals`, 5 control points, **control RMS 3D 0.086 m** (XY 0.009 m, Z 0.086 m), max 0.175 m on gcp3 (2 observations). `checkpointValidation: unavailable`, `checkpoints: null`. Full output in `qualification_v0.2.0/gcp_job_result.json`. |
| Viewer | Georeference: "Metric (GCP control) · 5 control pts, no checkpoints". Panel: "[METRIC SCALE] Ground control (GCP) … Control residuals only: they show fit to the points used for alignment, not independent accuracy. Checkpoints: not evaluated." (screenshot `qualification_v0.2.0/viewer_gcp_control.jpg`) |
| Reopen + export | Reloaded `ready` after restart; GLB 94.8 MB, LAZ, GeoTIFF, PDF all served |

For comparison, the PR #9 stills run (same points, ODM's own marks) gave control RMS 3D 0.079 m; the small difference is consistent with click quantisation at 1x zoom and video re-encoding.

## 6. Unresolved blockers and manual steps

| # | Blocker | Missing prerequisite | Severity for field beta |
|---|---|---|---|
| 1 | Packaged app never run on a clean Windows machine (also never done for 0.1.x) | A Windows 10/11 x64 VM or PC without Python, Node or Git, with virtualisation enabled for Docker Desktop/WSL2 | **Must pass once before the RC tag** |
| 2 | No run from genuine drone video + SRT | A real DJI (or similar) flight video with its SRT, ideally with surveyed targets visible | Field beta goal; not a gate |
| 3 | Installer unsigned | Code-signing certificate | Beta: document the SmartScreen prompt and checksum |

**Clean-Windows checklist (run once, record results in this file):**

1. Download `posEye-Windows-Installer-v0.2.0` from the latest green CI run on PR #11. `Get-FileHash -Algorithm SHA256 posEye.Setup.0.2.0.exe` must match that run's "Verify Installer Artifact" log.
2. Right-click → Properties → Details: Product name `posEye`, file version `0.2.0.0`. Install without admin elevation errors; check Desktop and Start Menu shortcuts.
3. Start posEye. Diagnostics must show API (port 8765), FFmpeg, Docker and NodeODM. If Docker is missing, follow the app's provisioning prompt; NodeODM must be `opendronemap/nodeodm:3.6.2`.
4. **Scenario 1:** New Project → your video + SRT (or `flight.mp4` + `flight.SRT` from `scripts/qualification/build_video.py`) → preset Low → wait for "Model ready". Close posEye completely, reopen, open the project, check the mesh renders, measure one distance, then export GLB, LAZ, GeoTIFF and Report and open each file.
5. **Scenario 2:** New Project with "Pause for ground control" ticked → wait for "Add ground control points". Close and reopen posEye; the project must still be waiting. Open frame tagger, enter the CRS header and surveyed points, mark each target in at least 3 frames (use 2x/4x zoom), Export gcp_list.txt, then Validate and continue. When ready, the viewer must say "Metric (GCP control) · N control pts, no checkpoints" and "Checkpoints: not evaluated".
6. Uninstall from Settings → Apps; check the install folder and shortcuts are gone.

## 7. Changes in this branch

- Version 0.2.0 everywhere the release procedure names (package.json and lockfile, orchestrator, preload/renderer fallbacks, `posEye.iss`, `version_info.txt`, installer README, AGENTS.md).
- **Fixed:** version strings had already drifted on `main` (`package-lock.json` said 0.1.5 while the app said 0.1.9). New regression test `apps/orchestrator/tests/test_release_versions.py` fails on any mismatch; it fails on `main` and passes here.
- `scripts/qualification/`: the dataset builder, GCP mapper and Playwright drivers used above, so the runs can be repeated.

No product code paths changed; no release blocker was found in the workflows themselves.

## 8. Known issues seen during the runs (not blockers)

- Viewer layer badges ("LAZ on disk", "GeoTIFF", "Available") and section headings render with very low contrast (near-invisible) in the left panel.
- The Consumer GNSS panel always says "±2–5 m horizontal", even when the source GNSS is RTK.
- `verticalDatum` is still hard-coded `WGS84_ellipsoidal` (baseline audit §2).
- Tagger drafts are lost on restart by design (PR #10); the screen says so.
- At 1x zoom the tagger shows a 2736 px frame about 1,170 px wide, so a click is about 2.3 px coarse; zoom 2x/4x for real marking.

Out of scope here, as requested: tagging enhancements, independent checkpoint evaluation, tagging and publishing the release.
