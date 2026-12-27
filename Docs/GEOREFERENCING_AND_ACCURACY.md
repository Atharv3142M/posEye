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
- **No accuracy figure is claimed** for posEye models in general. A project can be checked against independently surveyed points (see 5.4), and the result holds for that project, near those points.

### 5.2 Measurement Limitations & Disclaimers
- **Not Certified for Cadastral Surveying:** posEye reconstructions generated solely from drone video and standard consumer GNSS are intended for situational awareness, asset inspection, visualization, and preliminary planning. They are **not** certified for boundary surveys or legal property demarcation.
- **Ground Control Points (GCPs):** Survey-grade claims need surveyed control points *and* separate surveyed checkpoints, enough of them, and a survey that is itself more accurate than the model. posEye supports both roles, experimentally, and certifies nothing.
- **GCP residuals are control residuals, not accuracy.** When ODM output contains `odm_georeferencing/ground_control_points.geojson`, the job's `accuracy` block reports them with `accuracyKind: "control_residuals"`. They are in local ENU metres (east, north, up) about the OpenSfM reference, with the sign reconstructed minus surveyed, and `scaleSource: "gcp"`. They measure how well the model fits the GCPs that were used to align it. ODM 3.6.2 has no checkpoint role, so posEye measures checkpoints itself (see 5.4). Without them `checkpointValidation` is `"unavailable"`. Live-checked on 2026-12-18 with NodeODM 3.6.2 and a public RTK-surveyed still-image dataset (not video); see `apps/orchestrator/tests/fixtures/odm_3.6.2/SOURCE.md`. That run used 5 control points and gave a control RMS 3D of 0.079 m, which is fit to those points, not accuracy.

### 5.3 Submitting surveyed points (opt-in pause)
- **Opt in.** Tick "Pause to add surveyed points" when creating a project (`pauseForGcp: true` on `POST /jobs`). The default automatic video/SRT path is unchanged.
- **Pause.** After extraction, filtering, geotagging and optional masking, the job stops in `awaiting_gcp`. posEye writes `extract/frames_manifest.json` (name, role frame/mask, bytes, SHA-256, pixel size of every file it will upload). A paused job survives an app restart. On startup posEye validates every manifest record and re-hashes every staged file, so a same-size edit is caught. If the manifest is missing or malformed, a file is missing, added, changed or unreadable, only that job becomes `interrupted`, with the reason in its message.
- **Tag externally.** Open the frames folder (`GET /jobs/{id}/frames` lists the exact names) and prepare `gcp_list.txt` in the ODM 3.6.2 format: first line `EPSG:<code>`, `WGS84 UTM <zone><N|S>` or a `+proj` string, then `geo_x geo_y geo_z im_x im_y image_name [name]`, one pixel observation per line. Or use the in-app frame tagger (below).
- **In-app frame tagger.** In the paused job, "Open frame tagger" shows one staged frame at a time (`GET /jobs/{id}/frames/{name}` serves only manifest `frame` records of a job in `awaiting_gcp`; masks, other files and other jobs are refused). Enter the CRS header and each point's ID, role (control or checkpoint) and X, Y, Z, select a point and click its marker; clicking again moves it, and "Remove" deletes it from that frame. Clicks are mapped through the fitted, letterboxed image to original pixels (zoom 1x/2x/4x); clicks outside the image are ignored. "Export points" (`POST /jobs/{id}/gcp/export`) writes `gcp_tagger/gcp_list.txt` with the control points and `gcp_tagger/checkpoints.txt` with the checkpoints, and returns the validator's errors and warnings. Each attempt is written to its own temp files and validated; only a passing export replaces the previous files, so a failed export leaves the last valid files intact but never selects them. Points have stable internal keys, so renaming one never moves its marks, and blank or duplicate IDs block export with a message. An export result is dropped if the draft changed while it ran, and never replaces a file the operator picked themselves. The exported files are then submitted with the normal "Validate and continue".
- **Roles.** Each point is marked as control or checkpoint in the list ([screenshot](screenshots/1.2/checkpoints-tagger.jpg)).
- **Marks are saved.** Each edit is written to `gcp_tagger/tag_draft.json` in the job folder (`GET` and `POST /jobs/{id}/gcp/draft`), so marks survive closing the tagger, the app or the PC. A draft file that cannot be read is set aside under another name, not deleted, and the tagger says so.
- **Import points.** The tagger reads a CSV file (comma, semicolon or tab), or an earlier `gcp_list.txt` or `checkpoints.txt` with its marks. The first line of a CSV file must name the columns: `id` or `name`; `x`, `easting` or `longitude`; `y`, `northing` or `latitude`; `z`, `height` or `elevation`; and if wanted `role` (`control` or `checkpoint`). Names are required because surveyors write both X, Y and Y, X, and posEye does not guess. Without a role column, points become checkpoints if the file name contains "check", else control. If anything is wrong, nothing is imported.
- **Validate and submit once.** `POST /jobs/{id}/gcp {gcpPath, checkPath}` re-hashes the staged frames and checks each file against the engine contract and those exact images: header form, six numeric fields, case-sensitive frame names (masks rejected), pixel positions inside the image, one name per coordinate set. Under 3 observations per point or under 3 points are warnings, as in ODM. A rejected file leaves the job waiting with the errors recorded. An accepted file is copied into the job as `gcp_list.txt`, the job moves to `uploading`, and a second submission is refused. The frames are not re-extracted.
- **Roles.** Every point in `gcp_list.txt` is **control**, because ODM 3.6.2 has no checkpoint role. Checkpoints go into a separate `checkpoints.txt` of the same format. Either file may be left out; checkpoints alone need frames with GPS, which then places the model.
- **Result.** If the output has GCP residuals, `georeferencing.metricScaleStatus` becomes `gcp_control` and the viewer shows the control RMS with a control-only disclosure. If a GCP file was submitted but the output has none, `gcp.engineResiduals` is `missing` and the viewer warns not to assume GCP alignment.

### 5.4 Checking a model against independent points
Checkpoints are surveyed points the engine never gets. After the reconstruction posEye works out where the model puts them and compares that with the survey (`apps/orchestrator/src/orchestrator/checkpoints.py`).

![The error at three checkpoints beside the 3D model](screenshots/1.2/checkpoints-result.jpg)

- **Kept apart.** Only `gcp_list.txt` and the frames are uploaded. posEye refuses a checkpoint that has the same name as a control point, or lies within 0.1 m of one in plan, and one that lies more than 10 km from the flight, which usually means swapped axes or a wrong coordinate system.
- **Method.** For each checkpoint, posEye takes the engine's solved cameras (`odm_report/shots.geojson`, `cameras.json`) and finds the place whose projection lies closest to the marks (least squares over all marks, lens distortion included). It needs marks in at least 2 frames the engine placed, seen from directions at least 1° apart; 3 or more are advised, because with 2 a wrong mark can go unnoticed.
- **Result.** Reconstructed minus surveyed, in metres, in the project's grid: east, north and height for each point, and count, RMS (per axis, horizontal, 3D), mean, standard deviation and largest for all. `accuracy.checkpoints` holds the totals and `accuracy.checkpointReport` the points, method, both coordinate systems, frames used and warnings. The viewer shows them beside the 3D model.
- **Uncertainty.** `marking3D` estimates how much of a point's error the marks alone could cause: one standard deviation, taking at least 1 pixel of marking error. It leaves out errors of the cameras and of the survey. Errors of the survey are inside the residual. posEye does not know how good the survey is and cannot take them out.
- **Datum.** The survey's coordinate system is converted to the project's WGS 84 / UTM grid with PROJ. Heights are compared as numbers: posEye does not convert between ellipsoidal heights and heights above sea level unless the coordinate system states it. With control points from the same survey this cancels out. With checkpoints alone, the height error includes any difference between the drone's heights and the survey's. That can be tens of metres, or the whole height above sea level if the drone recorded no real altitude. If posEye and the engine convert the control points more than 1 cm apart, the report says so.
- **When it cannot be measured.** A point with too few placed frames, marks that do not meet or nearly parallel views is listed with the reason and left out of the totals. If none can be measured, or the engine's result lacks its cameras, the report says why and `checkpointValidation` is `"failed"`. The model is kept either way. Fisheye and other lens models than ODM's Brown and perspective are refused.
- **How to read it.** The numbers describe this model near these points. A handful of points is an indication; the [ASPRS standard (2023)](https://lidarmag.com/2023/10/06/the-asprs-positional-accuracy-standards-edition-2/) asks for at least 30 and for the survey's own error to be included. Choose checkpoints before looking at a result, spread them between the control points, and do not turn a bad checkpoint into a control point and keep the other numbers. The engine's fit to its control points and the pixel size on the ground (GSD) are not accuracy.
- **Not covered.** Points can only be added while a project is paused, not to a finished one, and checkpoints are not drawn on the map.

#### Checked so far
Two public flights, with checkpoints chosen before the run. The same calculation applied to the control points agrees with the engine's own residuals to within 1 cm on the first flight and 4 mm on the second.

| Flight | Quality | Control / checkpoints | RMS horizontal | RMS height | RMS 3D | Largest |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| [Helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht), 43 stills made into a video | Fast | 3 / 2 | 0.118 m | 0.785 m | 0.794 m | 1.048 m |
| The same frames and points, run again | Fast | 3 / 2 | 0.142 m | 1.210 m | 1.218 m | 1.671 m |
| [Phantom 4 RTK](https://zenodo.org/records/23249633), first 60 s of 4K video | Balanced | 6 / 3 | 0.073 m | 0.123 m | 0.143 m | 0.238 m |
| The same video, through the app's screens | Fast | 6 / 3 | 0.18 m | 0.07 m | 0.19 m | 0.27 m |
| The same video, drone GPS only | Fast | 0 / 3 | 18.6 m | 132.5 m | 133.8 m | 136.3 m |

The engine fitted its control points to under 0.01 m in the first flight and 0.043 m in the second. Both fits look several times better than the checkpoints do, which is why a fit is not an accuracy. In the last row the cameras lie about 1.4 m from where the control points put them, but the model hanging below them is tilted by 49°: the part of the flight used spans only 13 m, too little for GPS to fix which way is down. The heights start near zero because this drone's SRT gives only a height above take-off. Nothing else in the app showed that.

The first two rows used identical frames and points. The engine does not solve them the same way twice, and with three control points one checkpoint moved by 0.6 m. The check itself gives the same numbers every time for the same finished model. So a result holds for that one model, and running a project again needs a new check.

These are few runs with few points, not a claim about posEye. The first flight is kept as a test (`apps/orchestrator/tests/fixtures/checkpoints/`).

### 5.5 Other error sources
- **Optical Distortions:** Rolling shutter artifacts from non-global-shutter drone cameras and motion blur can introduce localized geometric variations.

---

## 6. Summary Specification

| Input | Coordinate system | Unit | Accuracy statement |
| :--- | :--- | :--- | :--- |
| Video + SRT | WGS 84 input, UTM output chosen by ODM | Metres, approximate | Limited by drone GNSS; not measured |
| Video only | Arbitrary | Model units | None |
| Video + control points (experimental) | WGS 84 / UTM | Metres | Fit to the supplied points only |
| Either of these with checkpoints (experimental) | WGS 84 / UTM | Metres | Error at those points, measured independently (5.4) |
