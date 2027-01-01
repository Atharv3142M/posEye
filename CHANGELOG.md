# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.1.0] - 2026-12-31

Latest stable release, unsigned Windows installer. Notes: [Docs/RELEASE_NOTES_v1.1.0.md](Docs/RELEASE_NOTES_v1.1.0.md). This entry is a pointer; the notes are the record. Nothing in this changelog was re-published or changed for the repository cleanup.

## [1.0.1] - 2026-12-29

Patch release on the 1.0 line (`release/1.0`), unsigned Windows installer. Notes: [release-bundles/1.0.1/RELEASE_NOTES_v1.0.1.md](release-bundles/1.0.1/RELEASE_NOTES_v1.0.1.md).

## [1.1.0-beta.1] - 2026-12-29 (pre-release)

Published as a GitHub pre-release, not marked latest. Notes: [Docs/RELEASE_NOTES_v1.1.0-beta.1.md](Docs/RELEASE_NOTES_v1.1.0-beta.1.md). It adds the v1.1 and v1.2 work listed here.

### Added
- **Map.** A finished project with a position on Earth can be shown as a flat map with the orthophoto, the flight path and the frames, in the project's own coordinate system, without an internet connection. Click a frame to compare its GPS position with where the engine placed the camera. The 3D view then looks from that camera, and double-clicking the model marks the place on the map. See [what each layer rests on](Docs/MAP_VIEW.md). The installer grows because it now carries GDAL and PROJ.
- **Heights on the map.** The surface (DSM) and ground (DTM) models the engine makes can be shown in colour with shading, and a click reads the stored heights at a place. posEye says what the heights are measured from, and that ground heights are an estimate. It also draws slope and contour lines, and an elevation profile along any line, which can be saved as CSV. See [Heights](Docs/MAP_VIEW.md#heights).
- **Notes and measurements on the map.** Draw notes, lines and areas; posEye keeps them with the project, with lengths and areas both flat and along the surface or ground. Export them as GeoPackage, GeoJSON or CSV. See [what the numbers mean](Docs/MAP_VIEW.md#notes-and-measurements).
- **Accuracy check with independent points (experimental).** Mark surveyed points as checkpoints and posEye keeps them from the engine, then shows how far the finished model is off at each one: east, north, height and the totals. It works with or without control points. See [how it is measured and what it means](Docs/GEOREFERENCING_AND_ACCURACY.md#54-checking-a-model-against-independent-points).
- **Point lists can be imported** into the frame tagger, from a CSV file or an earlier export, and marks are saved with the project. They used to be lost when posEye closed.
- **Resume.** A project that was interrupted, failed or cancelled can continue from its last finished step: the finished reconstruction, the work the engine still has, or the prepared frames. posEye first checks that these files and the input files are unchanged, and never starts again from the video by itself; that stays a separate button. Projects stopped by an earlier version can only start again. See [how it decides](Docs/PROJECT_MANIFEST.md#resuming).
- **Project record.** Every project now keeps `project_manifest.json`: input hashes, video timing, telemetry coverage, why each frame was kept or dropped, settings, engine version and options, and hashes of the exported files. It holds no coordinates or folder paths. Projects from earlier versions still open; what they never recorded is shown as not recorded. See [the format](Docs/PROJECT_MANIFEST.md).
- **Run again and compare.** Repeats a finished project from the same files and settings, stops if a file has changed, and shows what is the same.
- **Telemetry warnings before a run**: heights above take-off only, coordinates rounded to about 11 m, and an SRT whose length does not fit the video.

### Fixed
- **The 3D view labelled its own coordinates as east and north.** In a project with a position it now shows the project's real coordinates.
- **A Fast project with ground control points said nothing about how well it fits them**, and described its scale as ordinary GPS. The engine works this out together with its report, which Fast leaves out. Projects with control points now always ask for it.
- **Phantom 4 RTK flights lost all positions** when the drone wrote `RTK(...)` instead of `GPS(...)`, which it does while it receives corrections.
- **Deleting a stopped project left its work running in the engine**, and the next project waited behind it.
- `NODEODM_URL`, the way around a busy port 3000, was only used for the engine check. Projects still went to port 3000.
- **A project could wait forever at "Reconstruct"** when the engine had lost its work, for example after its container was replaced. It now stops with a reason and can be resumed.
- The progress screen stood still for a project that continued after posEye was reopened, such as one paused for ground control points.
- **The progress page did not open the 3D model when a project finished**, and asked the service for all its events again every second. The service now closes the event stream properly.
- Waiting projects run in the order they were added. The order used to be random.
- An app that closed while the 3D model was being prepared could show the project as completed without its coordinate system. It is now shown as interrupted and can be resumed.
- **Mavic Air 2 and Air 2S heights were treated as elevations.** These drones write height above take-off under the same name the Mavic 2 uses for absolute altitude, which put a model tens to hundreds of metres below its true elevation. It is no longer written as altitude, so such a model has no real elevations.
- **Drones that log once a second gave several stills the same position.** Positions are now interpolated. In a test with four flights the median error of the lookup fell from 3 to 6 m to about 0.5 m, or about 3 m where the drone rounds its coordinates.
- Height above take-off is now read from older DJI files, and the clock of the first Mavic Pro firmware.
- **Frame positions were slightly late.** Each still was taken up to half an interval after the time used to look up its GPS: about 0.15 s at 3 fps, or 2 m at 13 m/s.
- **The near-duplicate filter dropped frames the drone had moved for.** At 3 fps a 13 m/s pass kept 101 of 193 frames, with gaps up to 44 m. The filter compared brightness patterns. It now measures how far the picture moved and drops a frame only below 2% of its width, so a hover is still dropped. That pass keeps 166 frames with gaps up to 10 m. Reconstruction took 20% to 45% longer on the two flights tested. See [the benchmark](scripts/benchmark/README.md).

## [1.0.0] - 2026-12-27

First stable release. See [release notes](Docs/RELEASE_NOTES_v1.0.0.md) and [release plan](Docs/RELEASE_PLAN_1.0.md). Unsigned. The clean Windows 11 install test was waived by the owner and has not been run. Changes from 1.0.0-rc.1 are the version number and the notes; see the entries below for the content.

## [1.0.0-rc.1] - not released

Release candidate for testing. See the 1.0.0 [release notes](Docs/RELEASE_NOTES_v1.0.0.md) for the same content.

### Fixed
- **The LAZ export could be one small preview tile instead of the full point cloud.** On a real flight it held 41,906 of 6,240,239 points. The code was the same in every earlier version. Export again from a finished project to get the whole cloud.
- **Quality presets had no effect.** The selected quality was sent to NodeODM in a form it ignores, so Fast, Balanced and High all ran with the engine's defaults. Results and run times will differ from earlier versions.
- **GPS from many DJI and Autel drones was not read.** The DJI `longtitude` spelling, older DJI `GPS(...)` (longitude first), Matrice 300 and Autel formats are now parsed. Older versions could swap latitude and longitude for older DJI files.
- **First launch needed a restart.** posEye now waits for Docker's Linux engine, gets the image, starts the container and becomes ready in one launch. Failures stay on screen with a reason and **Retry setup**.
- **The app kept showing an engine that was not answering** after it had started.
- **Models looked almost black**, in the viewer and in exported GLB files opened elsewhere.
- **Closing the app left its backend running**, holding port 8765 and blocking upgrades.
- A `0, 0` position is treated as "no fix". Drone clock times without a time zone are no longer written as UTC GPS time.

### Changed
- New interface: Projects is the home screen, inputs are checked before a run starts, and the 3D view has one inspector. Light and dark themes.
- Electron 32 (no longer supported) to Electron 45.
- Documentation no longer states accuracy figures that were never measured.
- The README now states the licence in the `LICENSE` file: GNU GPL v3. It wrongly said MIT.
- The reconstruction engine is downloaded by digest, so it is always the build that was tested.

### Security
- Installer now includes the licence and third-party notices. CI publishes `SHA256SUMS.txt` and a manifest with the exact commit and dependency versions.

### Added
- **Opt-in GCP pause-and-submit (P1b):** a project can pause in `awaiting_gcp` after frame preparation. posEye records a hashed manifest of the staged frames, lists them for external tagging, validates an operator `gcp_list.txt` against the ODM 3.6.2 format and those exact images, then submits it with the frames once, without re-extracting. Paused jobs survive a restart. Every point is reported as control; checkpoint accuracy stays `unavailable`. The automatic video/SRT path is unchanged. On restart, a paused job's manifest records are validated and its frames re-hashed; a bad manifest or changed frame interrupts only that job, with the reason. Checked end to end against a real NodeODM 3.6.2 run; the GCP GeoJSON fixture is now that real capture.

- **In-app GCP frame tagger, first slice (P1c):** from a job paused in `awaiting_gcp`, "Open frame tagger" loads the staged frames one at a time (masks excluded, exact manifest names only), lets the operator enter a CRS header and surveyed points (ID, X, Y, Z), and click each point's marker on several frames. Observations are stored in original image pixels, at most one per point per frame, and can be moved or removed; each point shows how many frames it is marked on. "Export gcp_list.txt" writes the ODM 3.6.2 file into the job folder and runs the same P1b validator, then the existing "Validate and continue" submits it. Export only: the tagger submits nothing itself. Drafts are kept only while posEye stays open, and the screen says so.

### Fixed
- **Accuracy parser reads real ODM 3.6.2 GCP output:** `parse_odm_accuracy` now reads per-point residuals from `odm_georeferencing/ground_control_points.geojson` and reports them as control residuals. Units (ENU metres), sign convention, scale source and a disclosure are stated in the report. Checkpoint accuracy is reported as `unavailable`. Saved jobs with the old accuracy shape still load.

---

## [0.1.9] - 2026-11-12

### Added
- **Hardware-Aware NodeODM Execution Planning (`nodeodm_plan.cjs`):** Automated dynamic container resource planner that analyzes host CPU core count, total physical RAM, available swap, and NVIDIA GPU availability to compute safe execution parameters (`max-concurrency`, RAM limits, and GPU SIFT flags) without manual tuning.
- **Photogrammetric Coordinate System Alignment (`utils/coords.ts`):** Complete spatial transformation pipeline mapping OpenDroneMap Z-up coordinates to Three.js Y-up viewport standards. Automatically levels the ground plane, corrects camera pitch and roll, centers the bounding box at origin, and retains geographic offsets for coordinate readouts.
- **High-Resolution Windows Application Icons:** Multi-resolution branded icon assets (`posEye.ico`) embedded into the compiled Electron executable, NSIS installer, Windows taskbar group, and Desktop/Start Menu shortcuts.
- **Dedicated Test Suites:** Added `nodeodm_plan.test.cjs` verifying resource bounding algorithms, expanded `viewer_lifecycle.test.cjs` covering state transitions and canvas mounting, and `test_system_gpu.py` validating GPU hardware detection.

### Fixed
- **3D Viewer Infinite Reload Loop:** Resolved severe React state invalidation loop in `ThreeViewer.tsx` where unstable dependency references re-triggered asset fetches and WebGL canvas mounting continuously. Added model content hash tracking (`lastLoadedHashRef`) and geometry memoization to ensure stable, single-pass rendering.
- **GPU Pipeline Resource Allocation:** Fixed container crash caused by NodeODM exceeding default WSL2 memory limits when executing Poisson surface reconstruction on large image sets.

---

## [0.1.8.1] - 2026-11-11

### Added
- **Source Encoding Regression Gate (`test_source_encoding.py`):** Added automated CI regression tests ensuring all Python and configuration sources in the repository remain clean UTF-8 without NUL bytes or UTF-16 BOMs.
- **Draco GLB Integration Verification (`draco_decoder.test.cjs`):** Integrated real-world Draco-compressed binary glTF fixture (`box_draco.glb`) to validate runtime decoding pipelines.

### Fixed
- **Version Synchronization:** Unified version strings across Electron `package.json`, Orchestrator API (`ORCHESTRATOR_VERSION = "0.1.9"`), PyInstaller specification, and NSIS installer definitions.
- **Camera Framing Sequencing:** Refined camera bounding-box framing sequence in `ThreeViewer.tsx` to prevent camera clipping through low-altitude terrain meshes upon load completion.
- **Windows Path Normalization:** Corrected path separator handling in asset resolver routines to prevent backslash/forward-slash mismatch regressions under Windows environments.

---

## [0.1.8] - 2026-11-10

### Added
- **Offline Draco Decoder Path Resolution (`resolveDracoDecoderPath()`):** Dynamically computes relative and absolute URLs for bundled Draco WebAssembly decoders, preventing 404 lookup failures when opening nested routes such as `/viewer/:id`.
- **Static-Asset SPA Guard:** Configured custom protocol scheme handler (`poseye://app`) to return HTTP 404 for missing `.wasm`, `.js`, and `.css` assets instead of falling back to `index.html`, eliminating silent WebAssembly parse failures.
- **Draco Nested-Route Path Remapping:** Injected path normalization into `resolveAppAssetPath()` to automatically reroute nested requests containing `draco/` to the canonical `dist/draco/` asset directory.
- **45-Second Viewer Timeout Guard:** Added an automatic watchdog timer to the 3D model loader; if asset transfer or parsing stalls, the viewer gracefully transitions to `failed` and presents a diagnostic error card with a retry button.
- **Deferred Shader Compilation:** Wrapped `renderer.compile()` in `requestAnimationFrame()` to yield the main execution thread prior to heavy WebGL shader compilation, eliminating UI thread lockup on large meshes.
- **Explicit `framing` Phase:** Enhanced the model loading state machine with a dedicated `framing` stage between GPU upload and first render.
- **Sanitized Crash Dump Facility (`writeCrashDump`):** Implemented automated crash logging to `%APPDATA%/posEye/logs/` with Bearer tokens and sensitive query parameters automatically scrubbed.

### Fixed
- **Invisible Model on Deep Routes:** Fixed runtime bug where Draco-compressed models loaded on direct URL routes (`/viewer/job-uuid`) failed silently because the decoder could not locate `draco_decoder.wasm`.
- **UI Stutter During Mesh Initialization:** Eliminated frame drops during scene mount by deferring costly WebGL pipeline compilation.

---
## [0.1.7] - 2026-11-07

### Added
- Three.js `DRACOLoader` support with bundled official Draco WebAssembly decoders (`draco_decoder.wasm`, `draco_decoder.js` in `dist/draco/`), enabling decompression of Draco-compressed aerial meshes.
- Explicit multi-stage 3D model loading lifecycle (`initializing`, `fetching`, `parsing`, `uploading`, `rendering`, `loaded`, `failed`) with percentage download tracking and actionable error retry cards.
- Demand-driven rendering in `ThreeViewer.tsx` via `requestAnimationFrame` and `requestRender()`, stopping continuous 60–120 FPS loops when idle.
- Cached mesh references (`cachedMeshesRef`) and throttled raycasting, eliminating recursive scene traversal and resolving pointer lag on large models (>350,000 triangles).
- WebGL context loss and restoration handling (`webglcontextlost`, `webglcontextrestored`).
- Reusable `BrandLogo` component with inline SVG fallback to ensure posEye branding and wordmark are consistently displayed across all pages.
- Job processing duration metrics (`startedAt`, `completedAt`, `failedAt`, `cancelledAt`, `durationSeconds`) persisted to `job.json` and displayed across Projects, Processing, Dashboard, and Viewer.
- Live elapsed timer during active pipeline processing without fabricating ETA.
- NodeODM GPU SIFT feature extraction integration (`feature-extract-gpu: "true"`) and in-flight log detection (`gpu_sift_detected`).
- Granular `TimestampProvenance` capturing flight duration, reconstruction duration, telemetry coverage, and exact frame timestamps.

### Fixed
- Fixed permanently stuck `"Loading 3D mesh…"` failure caused by missing `DRACOLoader` instance on compressed GLB models.
- Fixed viewer cursor and camera stutter by replacing continuous scene traversal on pointer events with cached mesh intersection.

---

## [0.1.6] - 2026-11-07

### Added
- Synchronous preload environment hydration via `process.argv` (`--poseye-api-token`, `--poseye-api-base`, `--poseye-version`), eliminating token propagation race conditions and packaged 401 Unauthorized errors on initial load.
- Process-verified port reclaiming on port 8765 to safely terminate only verified stale posEye orchestrator processes while refusing to kill foreign processes.
- Automatic child process tree termination on Windows during `app.on("before-quit")`.
- Confined loopback network authorization interceptor in Electron restricted strictly to `http://127.0.0.1:8765` and `http://localhost:8765` on recognized API paths (`/jobs`, `/system`, `/health`, `/docs`, `/openapi.json`).
- Authenticated WebSocket events using documented subprotocol `poseye-auth.<token>`, removing duplicate in-band token handshakes and query-string secrets.
- Geospatial accuracy calculation engine (`apps/orchestrator/src/orchestrator/accuracy.py`) strictly rejecting incomplete or non-finite GCP residual records, distinguishing checkpoint vs. control point roles, preserving parse error diagnostics, and enforcing $\text{RMS}_{3D} = \sqrt{\text{RMS}_X^2 + \text{RMS}_Y^2 + \text{RMS}_Z^2}$.
- Timestamp provenance model tracking video creation time, telemetry timestamps, capture start/end, and generation time without date fabrication or ambiguous UTC fields.
- SRT telemetry coverage validation rejecting pre-flight video frames outside telemetry bounds rather than assigning fabricated coordinates.
- 8-stage NVIDIA GPU integration with exact image pinning (`opendronemap/nodeodm:3.6.2-gpu`), container CUDA execution verification (`nvidia-smi -L` inside container), and explicit separation between GPU hardware, container CUDA capability, and confirmed active GPU processing.
- First-launch diagnostics modal (`DiagnosticsModal.tsx`) and `GET /system/diagnostics` endpoint with whitelisted posEye environment variables and sanitized, exportable report (secrets redacted).
- Dedicated export panels in 3D Viewer for Point Clouds and Orthophotos with explicit disclaimers indicating interactive Potree and OpenLayers rendering are not implemented in this version.

### Fixed
- Fixed 3D viewer WebGL initialization error handling, ResizeObserver dimensions, and resource disposal (`OrbitControls.dispose()`).
- Fixed hardcoded version numbers across Dashboard and Settings.

---

## [0.1.5] - 2026-11-04

### Fixed
- Orchestrator `/health` answers immediately instead of blocking on Docker and GPU probes, so the desktop no longer treats a slow status check as a dead backend.
- Python startup probes each interpreter and skips a virtualenv whose base Python returns "Access is denied".
- FFmpeg resolution no longer crashes when the packaged layout has no repo root, and falls back to `PATH`.
- NodeODM starts with `--gpus all` when an NVIDIA GPU is present, and falls back to CPU if Docker rejects the GPU flags.
- Windows shortcuts and the taskbar identity use the posEye icon (`AppUserModelID` is set before the app is ready).
- Dashboard, sidebar, logs, settings, and the 3D viewer report real connection state and expose point-cloud and orthophoto previews.

## [Unreleased]

### Planned
- Ground Control Points (GCP) text import to enable improved georeferencing and accuracy validation.
- Volumetric analysis and elevation profile plotting backed by Digital Elevation Models (DEM/DTM).
- GPU-accelerated video decoding integration (NVDEC / QuickSync).

---

## [0.1.4] - 2026-11-03

### Added
- **Synchronous Preload Context Hydration with Sender Validation:** Added synchronous `envSync()` preload bridge method with strict sender validation (`isTrustedSender`), eliminating race conditions and ensuring API tokens and port configurations are immediately and safely available on the initial render frame without token exposure.
- **Strict Cross-Origin Security:** Configured FastAPI `CORSMiddleware` with an explicit origin allowlist restricted to desktop Electron origins (`null`, `file://`, `127.0.0.1:5173`, `localhost:5173`), preventing unrelated browser origins from accessing local loopback endpoints.
- **Explicit Asset MIME Types:** FastAPI now explicitly serves `model/gltf-binary` for `.glb`, `image/tiff` for `.tif`, and `application/octet-stream` for `.laz` downloads with cross-origin headers.
- **Multi-Path NVIDIA SMI Probing:** Enhanced GPU hardware discovery in `system.py` probing standard Windows system paths (`C:\Windows\System32\nvidia-smi.exe`, `C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe`) and exposing granular hardware, driver, and container capability flags.
- **Asynchronous Background Engine Provisioning:** Electron window launches immediately (< 300ms) while Docker Desktop startup and container status polling run in a non-blocking background task streaming `app-status` events.
- **Photogrammetry EXIF Timestamp Ingestion:** Injected `DateTimeOriginal`, `DateTime`, `DateTimeDigitized`, `GPSDateStamp`, `GPSTimeStamp`, and standard EXIF `GPSVersionID = (2, 3, 0, 0)` into extracted frames derived strictly from telemetry SRT logs or video container `creation_time` metadata without date fabrication.
- **Dark CAD Monochrome Design System:** Applied a clean, high-contrast engineering visual palette across all views, eliminating visual distractions and aligning with technical GIS/CAD tooling.
- **Multi-Resolution Windows Application Icon:** Embedded 16x16, 24x24, 32x32, 48x48, 64x64, 128x128, and 256x256 pixel layers into `posEye.ico`.

### Fixed
- **Packaged Electron 3D Viewer Asset Loading:** Configured explicit CORS origin allowlist on orchestrator endpoints to allow packaged Electron windows operating under `file://` or `null` origins to stream large 3D glTF models without silent fetch failures while blocking external web origins.
- **Electron WebContents Navigation on Download:** Programmatically intercepted deliverable export clicks via `window.electronAPI.downloadFile()` and attached `will-download`, `will-navigate`, and `setWindowOpenHandler` listeners to prevent window replacement.
- **OpenDroneMap 1970 Timestamp Anomaly:** Fixed OpenSfM and ODM quality reports defaulting flight timestamps to `01/01/1970 00:00:00` by ensuring all extracted frames possess valid EXIF dates and times derived from trustworthy source metadata.
- **Startup Frozen Window Delay:** Eliminated the 90–120s modal blocking freeze during Docker auto-start.

---

## [0.1.3] - 2026-11-01

### Added
- **Formal State Transition Graph:** Thread-safe state transition table with permanently immutable terminal states (`ready`, `cancelled`, `error`, `interrupted`) and monotonic progress enforcement.
- **Worker Registry & Cancellation Tracking:** Thread-safe worker process tracking with graceful termination, cancellation callbacks, and race-free job deletion safety (`HTTP 409 Conflict`).
- **Managed Subprocess Lifecycle:** Replaced blocking subprocess calls in extraction with managed `subprocess.Popen`, graceful shutdown timeout (2s), force-kill fallback, and cancellation file cleanup.
- **GLB Model Deep Validation:** Binary glTF header verification, JSON chunk structure check, non-empty vertex buffers, finite bounding boxes, and missing texture detection before transitioning to ready.
- **Strict Zip-Slip & Archive Security:** Path normalization rejection for directory traversal, drive letters, UNC paths, symlinks, encrypted archives, and zip bombs.
- **Local API Authentication:** Secured orchestrator with session-scoped `DT_API_TOKEN` across HTTP and WebSocket channels and removed wildcard CORS.
- **Windows Version Resource Embedding:** Standalone `posEye.Orchestrator.exe` compiled with embedded Windows version resource metadata (`0.1.3.0`, product name `posEye`).
- **Regression Test Coverage:** Expanded automated test suite from 26 to 43 passing unit and integration tests.

### Fixed
- **Desktop CI TypeScript Failure:** Resolved stale `georef` identifier in `Viewer.tsx`, restoring clean TypeScript compilation and automated desktop packaging in CI.
- **SRT Relative Altitude Promotion:** Removed dangerous fallback promoting relative flight altitude to absolute EXIF `GPSAltitude`. Added regex word boundary anchors (`\b`) to eliminate spurious pattern matching.
- **EXIF Altitude Reference Flag:** Configured `GPSAltitudeRef` to correctly encode 0 for above sea level and 1 for below sea level, leaving altitude unset when semantics are relative or unknown.
- **SRT Telemetry Bounds & Matching:** Enforced 1.5s maximum telemetry time delta tolerance and rejection of out-of-bounds geographic coordinates.
- **Duplicate Binary Bloat:** Removed redundant duplicate `orchestrator.exe` from desktop package resources, reducing installer payload size from ~273 MB to ~192 MB.
- **External Docker Container Preservation:** Electron quit lifecycle cleanly stops local orchestrator without killing external Docker daemon containers.
- **npm Dependency Hardening:** Resolved all critical npm vulnerabilities via explicit overrides for `tar` and `builder-util-runtime`.

### Added
- **Zip-Slip & Decompression Bomb Protection:** Hardened zip extraction with canonical path validation (`path.resolve().relative_to(dest_dir.resolve())`) and limits (50,000 files, 10 GB uncompressed size).
- **Startup Crash Recovery:** Automatically reconciles non-terminal jobs on startup, marking ready models as completed and incomplete runs as `interrupted` with a ready-to-retry state.
- **True WebGL Screenshot Capture:** Configured WebGLRenderer with `preserveDrawingBuffer: true` to prevent blank/black canvas exports.
- **Full Viewport Memory Disposal:** Hierarchically disposes geometries, materials, and textures on scene unmount to prevent GPU memory leaks.
- **WebODM Asset Inventory:** Exposed Digital Surface Models (`dsm.tif`), Digital Terrain Models (`dtm.tif`), and quality reports (`report.pdf`) with dedicated download endpoints and UI badges.
- **Orchestrator Rebranding:** First-class compilation to `posEye.Orchestrator.exe` with API identity verification on startup.

### Fixed
- **FFmpeg Health Status Bug:** Added explicit `"ok": True/False` in `system.py` to prevent false "Offline" display in UI sidebar.
- **Georeference Status Semantics:** Separated metadata presence (`geotagged > 0`) from photogrammetric georeferencing (`is_georeferenced`), with explicit consumer GNSS accuracy disclaimers.
- **SRT Time Tolerance & Out-of-Bounds Rejection:** Enforced 1.5s maximum telemetry time delta in `sample_at()` and validated latitude/longitude bounds.
- **Safe Job Deletion:** Returns HTTP 409 Conflict when attempting to delete an active running job.
- **Terminal State Guard:** Prevented late worker events from overwriting terminal states (`ready`, `error`, `cancelled`, `interrupted`).
- **WebSocket Resource Leak:** Added explicit `JobStore.unsubscribe()` in WebSocket endpoint disconnect handling.

---

## [0.1.1] - 2026-10-31

### Added
- **Unified Service Health Contract:** Standardized structured service state reporting across Docker, NodeODM, FFmpeg, and GPU in /health and /system/status.
- **Honest System Status UI:** Sidebar and Settings render explicit status badges (Running, Connected, Stopped, Offline, Missing, Checking) with contextual colored indicators and troubleshooting recovery tooltips.
- **Photogrammetry Stage Tracking:** Added parse_odm_phase() to recognize OpenSfM alignment, feature matching, OpenMVS densification, meshing, texturing, and orthophoto generation from NodeODM logs.
- **Elapsed Duration Clock & Diagnostic Log:** Real-time elapsed timer (MM:SS) in processing view with expandable diagnostic console.
- **Extreme Coordinate Centering:** Three.js scene normalization centering large geospatial/UTM coordinates to prevent depth-buffer jitter and clipping while preserving true coordinates in the HUD.
- **Interactive Measurement UX:** Dedicated measuring mode with crosshair cursor, surface hover preview ring, visual point markers, connecting line, distance calculation, clear controls, and Esc shortcut.
- **Draggable Viewer Sidebar:** Resizable left panel with draggable divider (220px–550px) and collapse/expand toolbar toggle.
- **Hardware Telemetry Fallback:** Non-NVIDIA GPU detection via Windows CIM/WMI without fabricating 0% utilization.

### Fixed
- **Timezone Offset Bug:** Replaced naive string slicing (.slice(11, 19)) with formatLocalTime(), eliminating the 5h30m time offset in Indian Standard Time (IST) and aligning with local system clock.
- **Console Message Duplication:** Deduplicated NodeODM heartbeat polling messages and suppressed consecutive identical stage/progress events in the job store.
- **Model Info Stuck on Loading:** Added explicit viewer state machine (idle, loading, ready, error, no_model) with direct BufferGeometry vertex and triangle calculation.
- **Camera Reset:** Unified resetCamera() via imperative ref handle, connecting both the toolbar button and R keyboard shortcut to fit camera to model bounding box.
- **Layer Visibility:** Synchronized mesh visibility toggle with Three.js rendering and replaced dummy layer checkboxes with honest status labels.

---

## [0.1.0] - 2026-10-29

### Added
- **Automated 11-Stage Pipeline:** Single-pass workflow from drone video and SRT telemetry to textured 3D glTF/GLB models.
- **Frame Preprocessing:** Bundled static FFmpeg frame sampling, Laplacian variance sharpness scoring, and 64-bit difference hashing (`dHash`) deduplication.
- **Telemetry Georeferencing:** Subtitle stream parser supporting DJI parenthesized, CSV, and key-value formats, with WGS84 EXIF GPS tag injection (`GPSLatitude`, `GPSLongitude`, `GPSAltitude`).
- **Interactive 3D Viewer:** WebGL Three.js viewport with OrbitControls, directional studio lighting, DoubleSide material rendering, camera reset (`R`), and two-click point-to-point Euclidean measurement.
- **Real-Time Progress HUD & Terminal:** Live 11-stage progress timeline with WebSocket event broadcasting and incremental OpenDroneMap console log streaming (`/task/{uuid}/output`).
