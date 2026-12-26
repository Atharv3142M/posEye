# Map view

A finished project that has a position on Earth can be shown as a flat map: **3D | Map** at the top of the viewer. It shows the orthophoto, the flight path and the frames. It needs no internet connection and loads no background map.

Everything is drawn in the project's own coordinate system, the one the exported GeoTIFF uses. The orthophoto is never reprojected or moved: at full zoom one of its pixels is one screen pixel.

![A frame selected on the map, with its GPS and camera positions](screenshots/1.2/map-frame.jpg)
*[Path5](https://zenodo.org/records/17990832) (CC BY 4.0) at Fast.*

## What each layer rests on

| Layer | Source | What it can tell you |
| --- | --- | --- |
| Orthophoto | `odm_orthophoto.tif` from the engine | Where the engine placed the ground. As good as the GPS or control points it used |
| Flight path | The telemetry file, converted from longitude and latitude | What the drone recorded. Positions closer than 0.25 m to the last one are left out, and the line breaks where positions are missing for more than 2 s |
| Frames, white | `shots.geojson` from the engine | Where the engine placed each camera |
| Frames, dashed | GPS stored in the frame | The engine did not place this frame |
| GPS to camera | The two positions of the same frame | How far two estimates lie apart. **This is not accuracy**, but one stretch far off the path can mean a bent model |

The inspector names the coordinate system, its EPSG code and unit, the pixel size, and the angle between grid north (up) and true north. Heights are not shown, because the engine does not report a vertical datum.

## What it does not show

- **Projects without GPS or control points.** ODM gives them made-up coordinates, so the Map button is off.
- **An orthophoto that is rotated, has clearly uneven pixels, has no position or is not an 8-bit colour picture.** The map says so and shows positions only.
- **The flight path of an older project whose telemetry file is gone or has changed.** From this version on each project keeps its own copy, `telemetry.srt`.
- Drone GPS uses WGS 84. In a system on another datum the conversion uses only what ships with posEye, without local correction grids, and can be metres off. The inspector says so.

## How it works

- `GET /jobs/{id}/map` gives the coordinate system, pixel grid, path and frames (`apps/orchestrator/src/orchestrator/geomap.py`).
- `GET /jobs/{id}/map/tiles/{level}/{column}/{row}` reads one 256-pixel tile straight from the exported GeoTIFF, which is only opened for reading. Level 0 has the original pixels; each level above halves them. NodeODM makes that file a Cloud Optimized GeoTIFF, which already holds smaller versions of the picture, so any zoom level reads only a few blocks and memory does not grow with the picture.
- GDAL and PROJ (through [rasterio](https://rasterio.readthedocs.io/)) read and convert; [Leaflet](https://leafletjs.com/) draws. GDAL may only open GeoTIFF here.
