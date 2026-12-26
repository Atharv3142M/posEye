# posEye — Georeferencing, Coordinate Systems & Accuracy Disclosures

This document details how posEye handles flight telemetry, associates GPS coordinates with extracted video frames, registers 3D reconstructions in coordinate space, maps photogrammetric data to WebGL viewports, and establishes transparent measurement accuracy boundaries.

---

## 1. Flight Telemetry Ingestion & Parsing

Most modern commercial and consumer camera drones (e.g., DJI Mavic, Phantom, Mini, Air; Autel EVO) record companion subtitle tracks (`.SRT`) containing per-frame or per-second flight telemetry.

posEye automatically parses and extracts telemetry from subtitle streams across multiple industry formats:

### Supported Formats
1. **DJI bracket format.** DJI spells longitude `longtitude`; both spellings are read.
   ```text
   [latitude: 36.558487] [longtitude: 128.730704] [rel_alt: 40.033 abs_alt: 153.179]
   ```
2. **Older DJI format:** `GPS(longitude, latitude, satellites)`. The Matrice 300 variant ending in `M` puts latitude first.
3. **Autel format:** `GPS(W: 109.339287, N: 40.768574, 2371.76m)`.

| Drone | Position | Height in the file | Checked with |
|---|---|---|---|
| Mavic 3 and others with `abs_alt` | yes | absolute and above take-off | real flight ([Path5](https://zenodo.org/records/17990832), CC BY 4.0), sample file |
| Mavic 2 (`FrameCnt`, `altitude`) | yes | absolute; some files have none | sample files |
| Mavic Air 2, Air 2S (`SrtCnt`, `altitude`) | yes | **above take-off only** | sample files |
| Mavic Pro, Matrice 300 (`BAROMETER`, `Hb`) | yes, 4 decimals | above take-off only | sample files |
| Phantom 4 Pro, Mavic Mini (`H`) | yes, 4 decimals | above take-off only | sample files |
| Phantom 4 RTK (`H`; writes `RTK` or `GPS` before the position) | yes | above take-off only | sample file, and a [flight with video](https://zenodo.org/records/23249633) |
| Mavic Air | none | none | sample file |
| Autel EVO II | yes | absolute | published excerpts only |

"Sample files" are the recordings in [DJI_SRT_Parser](https://github.com/JuanIrache/DJI_SRT_Parser) 1.3.10 (MIT). They show what the drone writes. They come without the video, so no reconstruction was made from them.

**Why `altitude` is read in two ways.** We compared the first `altitude` in public files with the ground height there ([terrain tiles](https://registry.opendata.aws/terrain-tiles/), 26 December 2026). `SrtCnt` files are far below the ground if the value is absolute: 27 m where the ground is at 198 m (Mavic Air 2 sample), 30 m at 142 m (the excerpt in ODM's own tests). A `FrameCnt` file from a Mavic 2 Zoom says 214 m where the ground is at 215 m. Neither says which vertical datum it uses.

4. **Comma-Separated Values (CSV) Format:**
   ```text
   1
   00:00:00,000 --> 00:00:00,500
   28.613900,77.209000,120.5,45,30,0,5.0,0.0,0.0,0,0,0,1,0
   ```
5. **Key-Value Pairs Format:**
   ```text
   1
   00:00:00,000 --> 00:00:01,000
   latitude: 28.613900 longitude: 77.209000 altitude: 120.5
   ```

Rows with latitude and longitude both `0` are treated as "no fix". The date in the file is the drone's own clock with no stated time zone, so it is written to EXIF `DateTimeOriginal` but not to the UTC GPS time fields.

### Matching stills to positions
Each still has an exact video time. Its position is interpolated between the start of the telemetry entry it falls in and the start of the next one. Gaps of up to 2 s are filled the same way. Without a usable next entry, the nearest position within 1.5 s is used. Any other still gets no position.

This matters for drones that write one entry a second, where every still in that second used to get the same position. Test: four 30 Hz flights (Path1, 3, 4 and 5 of the record above) thinned to 1 Hz, stills at 3 per second, distance to the full recording:

| Coordinates | One position per entry, median (max) | Interpolated, median (max) |
|---|---|---|
| 6 decimals | 3.3 to 5.5 m (10 m) | 0.4 to 0.5 m (1.4 m) |
| 4 decimals, as older DJI drones write | 4.9 to 5.8 m (16 m) | 2.9 to 3.5 m (7 m) |

It assumes that an entry holds the position at its start. This measures the lookup only, not the accuracy of the drone's GPS or of a model.

---

## 2. EXIF Metadata Injection & Altitude Semantics

For each retained frame passing the sharpness and movement filters:
1. **Coordinate Conversion:** Latitude and longitude decimal degrees are converted into EXIF-compliant Degrees, Minutes, and Seconds (DMS) rational fractions:
   $$\text{DMS} = [(\text{deg}, 1), (\text{min}, 1), (\text{sec} \times 1000, 1000)]$$
2. **Datum & Coordinate Boundaries:** All coordinates are referenced to the **WGS 84 (EPSG:4326)** geodetic reference system. Values outside valid geographic bounds ($[-90.0, 90.0]$ latitude, $[-180.0, 180.0]$ longitude) are rejected.
3. **Altitude Semantics:**
   - **Absolute Altitude:** Only the drone's reported absolute altitude is written into EXIF `GPSAltitude`. The SRT does not state its vertical datum.
   - **Relative Altitude:** Takeoff-relative flight altitude (e.g. `rel_alt`) is **never** promoted to absolute altitude in EXIF, preventing severe z-axis registration skew in photogrammetry solvers.
   - **Altitude Reference (`GPSAltitudeRef`):** Encoded as a byte flag according to EXIF specifications: `0` represents altitude above sea level; `1` represents altitude below sea level. Negative absolute altitudes are preserved using this reference flag.
4. **EXIF Injection:** Injected directly into the JPEG binary headers via `piexif` (`GPSLatitude`, `GPSLatitudeRef`, `GPSLongitude`, `GPSLongitudeRef`, `GPSAltitude`, `GPSAltitudeRef`).
5. **Temporal Metadata Injection:**
   - Standard EXIF temporal tags (`DateTimeOriginal`, `DateTime`, `DateTimeDigitized`, `GPSDateStamp`, `GPSTimeStamp`) and standard `GPSVersionID = (2, 3, 0, 0)` are injected using UTC/local time offsets derived from the source video and telemetry.
   - Eliminates OpenSfM and OpenDroneMap summary reports falling back to the Unix epoch default (`01/01/1970 00:00:00`), ensuring downstream GIS catalogues maintain correct temporal indices.

---

## 3. Scale Registration & Photogrammetry

When the geotagged JPEG image set is submitted to OpenDroneMap (NodeODM):

### With Telemetry (Georeferenced Mode)
- **OpenSfM Bundle Adjustment:** The photogrammetry solver uses camera GPS positions as initial priors in bundle adjustment optimization.
- **Metric Scaling:** Camera baseline distances solve the scale ambiguity inherent in monocular Structure from Motion (SfM).
- **Coordinate Transformation:** The dense point cloud and textured mesh are aligned to an appropriate local UTM projection (Universal Transverse Mercator) and scaled in real-world **meters**.

### Without Telemetry (Relative Mode)
- When no `.SRT` file is provided and frames lack EXIF GPS tags, monocular SfM cannot resolve real-world scale.
- The resulting 3D model is mathematically valid but scaled arbitrarily.
- **UI Disclosure:** posEye explicitly detects the absence of georeferencing and displays distances in **"model units"** rather than misleading meter units.

---

## 4. WebGL Coordinate Alignment & Viewport Transformation (`coords.ts`)

Drone photogrammetry engines (OpenDroneMap, OpenSfM, OpenMVS) compute coordinates in a **Z-up right-handed Cartesian coordinate system** where:
- $+X$ corresponds to Easting
- $+Y$ corresponds to Northing
- $+Z$ corresponds to elevation

Standard WebGL viewports, including Three.js, operate in a **Y-up right-handed coordinate system** where:
- $+X$ corresponds to viewport Right
- $+Y$ corresponds to viewport Up (Vertical)
- $+Z$ corresponds to viewport Backward (towards camera)

### 4.1 Rigid Spatial Rotation Matrix
To ensure that reconstructed drone terrain meshes rest horizontally rather than standing vertically on edge, posEye v0.1.9 applies a rigid coordinate transformation matrix in `apps/desktop/src/renderer/utils/coords.ts`:

$$\begin{bmatrix} X_{\text{three}} \\ Y_{\text{three}} \\ Z_{\text{three}} \end{bmatrix} = \begin{bmatrix} 1 & 0 & 0 \\ 0 & 0 & 1 \\ 0 & -1 & 0 \end{bmatrix} \begin{bmatrix} X_{\text{odm}} \\ Y_{\text{odm}} \\ Z_{\text{odm}} \end{bmatrix}$$

This aligns the photogrammetric terrain ground plane with the Three.js horizontal $X\text{–}Z$ plane and maps geographic elevation directly to the vertical $+Y$ axis.

### 4.2 Large Coordinate Jitter Mitigation
Reconstructed models in UTM coordinates have coordinates on the order of $10^5$ to $10^6$ meters. Uploading these values directly into 32-bit floating-point WebGL buffers causes severe vertex displacement jitter.

posEye resolves this by:
1. Computing the model's axis-aligned bounding box (`Box3`) in double precision.
2. Translating the geometry so that its geometric center sits precisely at $(0, 0, 0)$.
3. Storing the translation vector (`modelOffsetRef`) so that point-to-point measurement queries and coordinate readouts map back to true geographic UTM coordinates.

---

## 5. Accuracy Boundaries & Error Sources

### 5.1 What the GPS can support
- **Ordinary drone GNSS** is typically off by metres, horizontally and more so vertically. posEye has not measured this for any drone.
- **RTK/PPK:** posEye does not read fix status, so it never upgrades a flight to survey quality on its own.
- **No accuracy figure is claimed** for posEye models, relative or absolute. None has been checked against independently surveyed points.

### 5.2 Measurement Limitations & Disclaimers
- **Not Certified for Cadastral Surveying:** posEye reconstructions generated solely from drone video and standard consumer GNSS are intended for situational awareness, asset inspection, visualization, and preliminary planning. They are **not** certified for boundary surveys or legal property demarcation.
- **Ground Control Points (GCPs):** Survey-grade claims need surveyed control points *and* separate surveyed checkpoints. posEye supports only the first, experimentally.
- **GCP residuals are control residuals, not accuracy.** When ODM output contains `odm_georeferencing/ground_control_points.geojson`, the job's `accuracy` block reports them with `accuracyKind: "control_residuals"`. They are in local ENU metres (east, north, up) about the OpenSfM reference, with the sign reconstructed minus surveyed, and `scaleSource: "gcp"`. They measure how well the model fits the GCPs that were used to align it. Independent checkpoint accuracy is reported as `checkpointValidation: "unavailable"`, because ODM 3.6.2 has no checkpoint role. Since P1b, posEye can submit an operator-prepared GCP file (see 5.3). Live-checked on 2026-12-18 with NodeODM 3.6.2 and a public RTK-surveyed still-image dataset (not video); see `apps/orchestrator/tests/fixtures/odm_3.6.2/SOURCE.md`. That run used 5 control points and gave a control RMS 3D of 0.079 m, which is fit to those points, not accuracy.

### 5.3 Submitting GCPs (opt-in pause, external tagging)
- **Opt in.** Tick "Pause after frame preparation to add ground control points" when creating a project (`pauseForGcp: true` on `POST /jobs`). The default automatic video/SRT path is unchanged.
- **Pause.** After extraction, filtering, geotagging and optional masking, the job stops in `awaiting_gcp`. posEye writes `extract/frames_manifest.json` (name, role frame/mask, bytes, SHA-256, pixel size of every file it will upload). A paused job survives an app restart. On startup posEye validates every manifest record and re-hashes every staged file, so a same-size edit is caught. If the manifest is missing or malformed, a file is missing, added, changed or unreadable, only that job becomes `interrupted`, with the reason in its message.
- **Tag externally.** Open the frames folder (`GET /jobs/{id}/frames` lists the exact names) and prepare `gcp_list.txt` in the ODM 3.6.2 format: first line `EPSG:<code>`, `WGS84 UTM <zone><N|S>` or a `+proj` string, then `geo_x geo_y geo_z im_x im_y image_name [name]`, one pixel observation per line. Or use the in-app frame tagger (below).
- **In-app frame tagger (export only).** In the paused job, "Open frame tagger" shows one staged frame at a time (`GET /jobs/{id}/frames/{name}` serves only manifest `frame` records of a job in `awaiting_gcp`; masks, other files and other jobs are refused). Enter the CRS header and each point's ID and X, Y, Z, select a point and click its marker; clicking again moves it, and "Remove" deletes it from that frame. Clicks are mapped through the fitted, letterboxed image to original pixels (zoom 1x/2x/4x); clicks outside the image are ignored. "Export gcp_list.txt" (`POST /jobs/{id}/gcp/export`) writes `gcp_tagger/gcp_list.txt` in the job folder and returns the P1b validator's errors and warnings. Each attempt is written to its own temp file and validated; only a passing export replaces the previous `gcp_list.txt` (atomically), so a failed export leaves the last valid file intact but never selects it. Points have stable internal keys, so renaming one never moves its marks, and blank or duplicate IDs block export with a message. An export result is dropped if the draft changed while it ran, and never replaces a GCP file the operator picked themselves. The exported file is then submitted with the normal "Validate and continue". Drafts live only in memory for the current app session; export to keep them. Every point is control; candidate-frame sorting, checkpoint roles and draft persistence come later.
- **Validate and submit once.** `POST /jobs/{id}/gcp {gcpPath}` re-hashes the staged frames and checks the file against the engine contract and those exact images: header form, six numeric fields, case-sensitive frame names (masks rejected), pixel positions inside the image, one name per coordinate set. Under 3 observations per point or under 3 points are warnings, as in ODM. A rejected file leaves the job waiting with the errors recorded. An accepted file is copied into the job as `gcp_list.txt`, the job moves to `uploading`, and a second submission is refused. The frames are not re-extracted.
- **Roles.** Every point in the file is **control**. ODM 3.6.2 has no checkpoint role, so `gcp.checkpointCount` is 0 and checkpoint accuracy stays `unavailable`. Do not put checkpoints in the file: they would be used for alignment and their residuals would look like accuracy.
- **Result.** If the output has GCP residuals, `georeferencing.metricScaleStatus` becomes `gcp_control` and the viewer shows the control RMS with a control-only disclosure. If a GCP file was submitted but the output has none, `gcp.engineResiduals` is `missing` and the viewer warns not to assume GCP alignment.
- **Optical Distortions:** Rolling shutter artifacts from non-global-shutter drone cameras and motion blur can introduce localized geometric variations.

---

## 6. Summary Specification

| Input | Coordinate system | Unit | Accuracy statement |
| :--- | :--- | :--- | :--- |
| Video + SRT | WGS 84 input, UTM output chosen by ODM | Metres, approximate | Limited by drone GNSS; not measured |
| Video only | Arbitrary | Model units | None |
| Video + GCP file (experimental) | CRS stated in the file | Metres | Fit to the supplied points only |
| Any, with independent checkpoints | - | - | Not supported yet; reported as `unavailable` |
