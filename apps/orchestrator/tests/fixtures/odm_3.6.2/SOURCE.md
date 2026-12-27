# ODM 3.6.2 GCP fixtures (real capture)

`ground_control_points.geojson` was **captured from a real run** on 2026-12-18. It replaces
an earlier hand-built file that was written from the upstream source code. The file is
unedited: it contains only public survey coordinates, posEye frame names and residuals, so
nothing had to be removed.

## Provenance

| Item | Value |
|---|---|
| Engine | `opendronemap/nodeodm:3.6.2` (`sha256:fcd99eb23d8db194a7d1dc95f029f518283b3d6be32dd64422395f4e7af56720`), CPU, `/info` engineVersion 3.6.2 |
| posEye | PR #9 branch (P1b), `JobStore` pause → submit → resume, preset `low` |
| Data | [OpenDroneMap/odm_data_helenenschacht](https://github.com/OpenDroneMap/odm_data_helenenschacht) @ `eece33e9`, GPL-3.0. Autel Evo II Pro RTK, 5472x3648 nadir stills; GCPs surveyed with Emlid Reach RS2 (NTRIP, stated 1-2 cm). |
| Subset | `MAX_0020.JPG`–`MAX_0062.JPG` (43 images), copied to posEye's staged-frame names `image_000001.jpg`–`image_000043.jpg` in order. |
| GCP file | `gcp_list.txt` here: the dataset's `GCP/gcp_list.txt` (header `EPSG:4326`) reduced to the 17 observation lines that fall in the subset, image names mapped as above, point names `gcp1`–`gcp5`. SHA-256 `a099ac70…13e8b`; posEye's validator accepted it with one warning (gcp3 tagged in 2 images). |
| Archive path | `odm_georeferencing/ground_control_points.geojson` inside `all.zip` |

**Not a video run.** The dataset has no video, so posEye's frame extraction was replaced by
copying these stills. Everything after extraction was real: manifest, restart, validation,
NodeODM upload, ODM processing, download, parsing and GLB conversion.

## What the run confirmed

- NodeODM started ODM with `--gcp .../gcp/gcp_list.txt` (the file travelled in the `images` field).
- ODM logged `17 GCP points will be used for georeferencing`, `Generated coords file from GCP: WGS84 UTM 33N`,
  and an OpenSfM config with `bundle_use_gcp: yes` and `bundle_use_gps: no`.
- Output CRS `+proj=utm +zone=33 +datum=WGS84 +units=m +no_defs`.
- GeoJSON properties are exactly `id`, `observations[{shot_id, annotated, reprojected}]` and
  `error` (3-element list), as predicted from the source. `observations` lists only the
  observations OpenSfM used (gcp2 has 5).
- posEye result: `accuracyKind: control_residuals`, 5 control points, control RMS 3D 0.079 m
  (max 0.158 m on gcp3), `metricScaleStatus: gcp_control`, `checkpointValidation: unavailable`.

## Reading the numbers

All points are **control**: they were used in the bundle adjustment, so these residuals show
fit, not independent accuracy. Units are metres in local ENU about the OpenSfM reference;
the sign is reconstructed minus surveyed (OpenSfM c532843 `opensfm/stats.py` `gcp_errors()`;
ODM v3.6.2 `stages/odm_georeferencing.py`).

# Camera positions fixture

`shots.geojson` holds 6 of the 166 cameras of a real run on 2026-12-26: [Path5](https://zenodo.org/records/17990832)
(CC BY 4.0), prepared by posEye at 3 fps, preset `low`, same engine image as above. It was written by the engine's own
`opendm/shots.py` from the run's `reconstruction.json`, and thinned to every 33rd camera. ODM gives each camera twice:
`geometry` in longitude and latitude, `translation` in the project's CRS (`+proj=utm +zone=52 +datum=WGS84 +units=m`).
The map tests use that pair to check posEye's own conversion.
