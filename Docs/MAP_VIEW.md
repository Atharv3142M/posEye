# Map view

A finished project that has a position on Earth can be shown as a flat map: **3D | Map** at the top of the viewer. It shows the orthophoto or the heights of the surface and the ground, with the flight path and the frames on top. It needs no internet connection and loads no background map.

Everything is drawn in the project's own coordinate system, the one the exported GeoTIFF uses. The orthophoto is never reprojected or moved: at full zoom one of its pixels is one screen pixel.

![A frame selected on the map, with its GPS and camera positions](screenshots/1.2/map-frame.jpg)
*[Path5](https://zenodo.org/records/17990832) (CC BY 4.0) at Fast.*

## What each layer rests on

| Layer | Source | What it can tell you |
| --- | --- | --- |
| Orthophoto | `odm_orthophoto.tif` from the engine | Where the engine placed the ground. As good as the GPS or control points it used |
| Surface heights (DSM) | `dsm.tif` from the engine, made at Balanced and above | The highest reconstructed points, with trees, buildings and vehicles |
| Ground heights (DTM) | `dtm.tif` from the engine, made at High and above | The ground alone, **as the engine estimates it**. See [Heights](#heights) |
| Flight path | The telemetry file, converted from longitude and latitude | What the drone recorded. Positions closer than 0.25 m to the last one are left out, and the line breaks where positions are missing for more than 2 s |
| Frames, white | `shots.geojson` from the engine | Where the engine placed each camera |
| Frames, dashed | GPS stored in the frame | The engine did not place this frame |
| GPS to camera | The two positions of the same frame | How far two estimates lie apart. **This is not accuracy**, but one stretch far off the path can mean a bent model |

The inspector names the coordinate system, its EPSG code and unit, the pixel size, and the angle between grid north (up) and true north.

## Heights

Choose **Surface heights** or **Ground heights** under Picture. Click any place to read both, how far the surface lies above the ground there, and the slope.

- **Read-outs are exact.** They are the values stored in that cell of the exported GeoTIFF. The coloured picture is only for looking at: zoomed out, one screen pixel is the average of the cells it covers.
- **Colours** run from the 2nd to the 98th percentile, so that a few stray points do not squeeze everything else into one colour. Heights outside take the colours at the ends, which is what ≤ and ≥ in the legend mean. Both layers share one range, so a colour means the same height in both.
- **Shading** uses light from the north-west, 45° up, with heights not exaggerated. Level ground keeps exactly the colour of the legend; slopes towards the light are lighter and slopes away from it darker. It is worked out at the zoom on screen, so fine texture appears as you zoom in.
- **Slope** is given in degrees, from the average heights of squares 1 m wide (Horn's method, as in GDAL and QGIS). Taken from single 5 cm cells it would mostly show noise. A curb or a wall is therefore blurred over 2 to 3 m. A square beside a gap has no slope. The number you read uses every cell; the picture uses larger steps when zoomed far out.
- **Contour lines** follow the heights on show, or the ground heights over the orthophoto. They use the same 1 m averages, so single stones do not make rings. Every fifth line is thicker. Exactly level ground gets no line.
- **Empty cells** stay clear, have no height and cast no shadow. But the engine closes most gaps itself, also under trees and buildings, by blending in the heights around them. **Its files do not mark which cells were filled in**, so posEye cannot show that. With shading on, smooth patches with straight edges, common on water, are usually filled in.
- **Ground heights are an estimate.** The engine decides by shape which points are ground. Steep slopes, walls and low plants can end up on the wrong side.
- **What zero means.** With ground control points, heights follow the height system of those points. With drone GPS, they rest on the altitude the drone recorded, whose height system is not named and which can be off by tens of metres. Without a recorded altitude they are not elevations at all. The inspector says which of these applies. Differences within one project do not depend on it, but they have not been checked against surveyed heights either.

![Orthophoto, surface heights and ground heights of the same bridge](screenshots/1.2/map-heights.jpg)
*The same place as orthophoto, surface and ground. The bridge and the bushes are gone from the ground heights. The patches with straight edges are the river, where the engine found few points and filled in the rest. First 25 s of Path5 (CC BY 4.0) at Balanced, with a DTM.*

### Elevation profile

Choose **Profile**, then click the start and the end of a line. The chart shows the stored heights of surface and ground, cell by cell and not averaged, or at 4,000 places if the line crosses more cells than that. It breaks where a file has no height. Point at the chart, or use the arrow keys, to read a place and see it on the map. **Save as CSV** writes every value with its position. Lengths are measured on the map's flat grid, which in UTM differs from the ground by up to 0.1%, plus the effect of height.

![An elevation profile across the bridge](screenshots/1.2/map-profile.jpg)
*Across a bridge, with contour lines of the ground every 2 m. The bridge deck is ragged because this short cut of the flight saw little of it. Path5 (CC BY 4.0).*

posEye leaves a height file out, and says why, when it has no position, is rotated, uses another coordinate system than the project, does not mark its empty cells, or uses a coordinate system that is not in metres.

## Going between the map and the 3D view

The map and the 3D view share one selection.

- **Click a frame on the map**, then open 3D: the view looks from that frame's camera, in the direction the engine worked out. **Previous** and **Next** do the same in the 3D view. A frame the engine did not place shows the ground below its GPS position instead.
- **Click any other place on the map**, then open 3D: the view turns to the highest surface of the model there. posEye says so when the model does not reach that place.
- **Double-click the 3D model**: the view goes to that point, and the map marks it.
- Opening the map without selecting anything leaves the 3D view as it was.

![The 3D view from a frame's camera, left, and the frame itself, right](screenshots/1.2/frame-in-3d.jpg)
*The model seen from the camera of frame 41, and that frame. The video camera's lens is wider than the 3D view. Path5 (CC BY 4.0) at Balanced.*

Coordinates under the pointer in the 3D view are the project's own, the same as on the map. The height, H, is the engine's and has no known vertical datum.

## What it does not show

- **Projects without GPS or control points.** ODM gives them made-up coordinates, so the Map button is off.
- **An orthophoto that is rotated, has clearly uneven pixels, has no position or is not an 8-bit colour picture.** The map says so and shows positions only.
- **The flight path of an older project whose telemetry file is gone or has changed.** From this version on each project keeps its own copy, `telemetry.srt`.
- Drone GPS uses WGS 84. In a system on another datum the conversion uses only what ships with posEye, without local correction grids, and can be metres off. The inspector says so.

## How it works

- ODM subtracts an offset from the model's coordinates and writes it in `coords.txt`. posEye adds it back, and links the two views only if the model's centre then lies on the map. Camera directions come from `rotation` in `shots.geojson`.
- `GET /jobs/{id}/map` gives the coordinate system, pixel grid, path and frames (`apps/orchestrator/src/orchestrator/geomap.py`).
- `GET /jobs/{id}/map/tiles/{level}/{column}/{row}` reads one 256-pixel tile straight from the exported GeoTIFF, which is only opened for reading. Level 0 has the original pixels; each level above halves them. NodeODM makes that file a Cloud Optimized GeoTIFF, which already holds smaller versions of the picture, so any zoom level reads only a few blocks and memory does not grow with the picture.
- `GET /jobs/{id}/map/heights/{dsm|dtm}/{height|shaded|slope|contours}` draws one 256-pixel picture of any rectangle, because the height files have their own cells, which do not line up with those of the orthophoto (`apps/orchestrator/src/orchestrator/terrain.py`). It reads the smaller copies in the file when zoomed out. On a file of 20,000 × 20,000 cells (1 km² at 5 cm, 1.3 GB) a picture took at most 60 ms and the process stayed below 140 MB.
- `GET /jobs/{id}/map/heights?x=&y=` gives the stored heights and the slope at one place, `GET /jobs/{id}/map/profile?x0=&y0=&x1=&y1=` the stored heights along a line.
- GDAL and PROJ (through [rasterio](https://rasterio.readthedocs.io/)) read and convert; [Leaflet](https://leafletjs.com/) draws. GDAL may only open GeoTIFF here.
