# ground_control_points.geojson fixture

**Not captured from a real run.** The structure was written by hand to match the
writer code at the pinned engine versions. The values are illustrative. Replace
this file with one taken from a real `opendronemap/nodeodm:3.6.2` task that was
given a GCP file, once posEye can submit one.

Archive path: `odm_georeferencing/ground_control_points.geojson` inside `all.zip`.
NodeODM v3.6.2 `libs/Task.js` (around line 452) archives the whole
`odm_georeferencing` folder.

## Writer chain (verified against upstream source)

1. OpenSfM `c5328439465e6ace011f39077d1077d7b1cdd65d` (the commit that ODM v3.6.2
   pins in `SuperBuild/cmake/External-OpenSfM.cmake`), `opensfm/stats.py`
   `gcp_errors()`, lines 220-287:
   - `e = triangulated - gcp_enu`. The sign is **reconstructed minus surveyed**.
   - Both terms come from `reference.to_topocentric(...)`. They are local
     **ENU metres** (x east, y north, z up) about the OpenSfM reference LLA,
     not the output CRS.
   - The function writes `{id, coordinates, observations, error}` per GCP to
     `opensfm/stats/ground_control_points.json`. A GCP that cannot be
     triangulated is skipped and is missing from the file.
   - `observations` holds `{shot_id, annotated, reprojected}`, with image
     coordinates normalised to 0..1.
   - `stats.json["gcp_errors"]` gets only an aggregate dict
     (`_gps_gcp_errors_stats`), not a per-point list.
2. ODM v3.6.2 `opendm/osfm.py` `ground_control_points()` (around line 601) reads that file.
   It replaces `coordinates` with projected coordinates and passes `error`
   through unchanged.
3. ODM v3.6.2 `stages/odm_georeferencing.py`, lines 85-109, writes the GeoJSON:
   `properties = gcp.copy()` minus `coordinates`, so the property keys are
   `id`, `observations` and `error` (a 3-element list). The geometry is the
   point transformed to EPSG:4326. `error_x/error_y/error_z` and
   `observations_count` exist only in the `.gpkg` written alongside it.

All points in this file are **control** points: ODM's GCP file format
has no checkpoint role, and every listed GCP is used in the bundle adjustment.
ODM sets `bundle_use_gcp: yes` and `bundle_use_gps: no` unless `--force-gps` is
given (`opendm/osfm.py` lines 337-341). posEye never passes `--force-gps`.
These residuals measure how well the model fits the control points. They are
not independent accuracy.
