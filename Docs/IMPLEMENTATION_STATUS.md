# posEye — Implementation Status

**Date:** 2026-11-15  
**Product:** posEye (v0.1.9 Production Release)  
**Spec Reference:** [MVP_Spec.md](MVP_Spec.md)  
**Current Audit:** [CURRENT_STATE.md](CURRENT_STATE.md)  
**Baseline reconciliation (2026-12-18):** [BASELINE_AUDIT_v0.1.9.md](BASELINE_AUDIT_v0.1.9.md) supersedes the rows marked *Partial* below.

---

## Verified Capabilities (Tested in v0.1.9)

| Subsystem | Architectural Capability | Verified Status |
|---|---|:---:|
| **FFmpeg Extraction** | Static local binary resolution (`third_party/ffmpeg.exe`), subprocess-managed extraction, cancellation kill | **Verified** |
| **Quality Filtering** | OpenCV Laplacian variance sharpness thresholding, optical-flow movement filter | **Verified** |
| **Telemetry Parsing** | Multi-format SRT parser (DJI parenthesized, CSV, key-value pairs) with pre-flight offset coverage rejection | **Verified** |
| **EXIF Ingestion** | WGS 84 DMS coordinates, AMSL altitude (`GPSAltitudeRef` 0/1), verified container/cue timestamps without date fabrication | **Verified** |
| **Accuracy Engine** | Residual math, non-finite checks, strict rejection of missing measurements, distinct control vs checkpoint evaluation. Reads ODM 3.6.2 `odm_georeferencing/ground_control_points.geojson` as **control residuals** (ENU metres, reconstructed minus surveyed). Measures held-out checkpoints itself from the engine's solved cameras (GEOREFERENCING_AND_ACCURACY.md §5.4). Checked on two public flights, one of them video, with 5 checkpoints in all. | **Partial** |
| **Dynamic Masking** | Optional YOLOv8n object segmentation generating `_mask.JPG` obstacle masks | **Verified** (when `ultralytics` installed) |
| **State Machine Engine** | Immutable terminal states (`ready`, `error`, `cancelled`, `interrupted`), monotonic progress | **Verified** |
| **Local API Security** | Loopback binding (`127.0.0.1`), session bearer token (`DT_API_TOKEN`), strict origin-isolated CORS, process-verified port reclaim | **Verified** |
| **Engine Orchestration** | Asynchronous NodeODM dispatch, incremental log streaming, photogrammetry phase parsing | **Verified** |
| **Hardware Execution Planning** | `nodeodm_plan.cjs` chooses CPU vs GPU image and container lifecycle; `presets.py` picks a quality preset from RAM/cores. No container CPU/memory limits are set | **Partial** |
| **Archive Security** | Canonical path validation against directory traversal (Zip-Slip) and decompression bombs | **Verified** |
| **Format Conversion** | Trimesh OBJ to binary GLB (`model.glb`) with deep structural validation and bounding box checks | **Verified** |
| **Draco Mesh Decompression** | Bundled offline WebAssembly decoders (`dist/draco/`), SPA route 404 guard, canonical deep route remapping | **Verified** |
| **3D WebGL Viewer** | Demand-driven Three.js viewport (`requestRender`), OrbitControls, DoubleSide rendering, origin centering, camera reset (`R`), wireframe toggle | **Verified** |
| **Coordinate Transformation** | Photogrammetric Z-up to Three.js Y-up transformation (`utils/coords.ts`), horizontal ground leveling, elevation alignment | **Verified** |
| **Viewer Lifecycle Stability** | Content hash tracking (`lastLoadedHashRef`), geometry memoization, elimination of infinite canvas reload loops | **Verified** |
| **Measurement Tool** | Two-click Euclidean distance tool with surface preview and relative vs metric scale disclosures | **Verified** |
| **Execution Duration Metrics** | Monotonic duration tracking (`startedAt`, `completedAt`, `durationSeconds`) and live elapsed timeline HUD | **Verified** |
| **Deliverable Exports** | Programmatic navigation-safe download for GLB, LAZ point clouds, GeoTIFF, and PDF quality reports | **Verified** |
| **GPU Detection** | Exact pinned image contract (`opendronemap/nodeodm:3.6.2-gpu`), container CUDA execution verification, honest state separation | **Verified** |
| **Diagnostics System** | First-launch diagnostics with whitelisted safe environment variables, secret redaction, and sanitized crash dumps | **Verified** |
| **Desktop Packaging** | Standalone `posEye.Orchestrator.exe` with Windows version metadata, packaged NSIS installer (`posEye.Setup.0.1.9.exe`), multi-res icon | **Verified** |

---

## Current Engineering Disclosures & Boundaries

| Capability | Current Architectural Status | Notes |
|---|---|---|
| **Absolute Coordinates HUD** | Local model XYZ centered at origin; global coordinates displayed via stored offset | Full geographic CRS projection HUD planned for post-MVP. |
| **Point Cloud & Orthophoto Viewers** | LAZ and GeoTIFF are direct exports. Mesh viewer overlays a "Points" layer that streams the LAZ cloud as a COPC octree by area, up to 3 million points on screen (OBJ vertices when no LAZ exists) and an orthophoto image stretched to the mesh bounds (not georeferenced) | In-app interactive Potree and OpenLayers viewers are planned roadmap items, not implemented in this build. |
| **Surface Area & Volume** | Point-to-point Euclidean distance implemented | Volumetric calculations backed by DEM/DTM are slated for v0.2.0. |
| **Ground Control Points (GCP)** | Telemetry GPS bundle adjustment and ODM residual stats parsed with strict validation | Opt-in pause after frame preparation accepts an externally prepared `gcp_list.txt`, validates it against the staged frames and submits it once (P1b; see GEOREFERENCING_AND_ACCURACY.md §5.3). The control points and the checkpoints are separate files; the engine only gets the first. One real ODM 3.6.2 run confirmed the file is applied (`bundle_use_gcp: yes`, `bundle_use_gps: no`). An in-app frame tagger (P1c first slice) sets each point's role, imports point lists, saves the marks and exports both files for that same submit path. Not yet: adding checkpoints to a finished project, checkpoints on the map, an exported quality report. |
| **Clean-Machine Verification** | Build and test suite verified (82 passed + 1 fixture skip Python, 33 Desktop tests, Vite build, packaged NSIS installer) | Clean-machine Windows VM execution without developer tools remains an active verification gate. |

---

## Explicit Non-Goals (Out of Scope for MVP)

- Multi-drone flight data fusion or distributed cluster processing.
- Real-time video processing during drone flight.
- Remote cloud processing or external telemetry transmission.
- Simulated or fabricated hardware utilization metrics.
- In-place video editing or video color grading.