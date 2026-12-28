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

Choose **Line** and click two or more points, or open a line drawn earlier. The chart below the map shows the stored heights of surface and ground along it, cell by cell and not averaged, or at about 4,000 places if the line crosses more cells than that. It breaks where a file has no height. Point at the chart, or use the arrow keys, to read a place and see it on the map. **Save as CSV** writes every value with its position.

![An elevation profile across the bridge](screenshots/1.2/map-profile.jpg)
*Across a bridge, with contour lines of the ground every 2 m. The bridge deck is ragged because this short cut of the flight saw little of it. Path5 (CC BY 4.0).*

posEye leaves a height file out, and says why, when it has no position, is rotated, uses another coordinate system than the project, does not mark its empty cells, or uses a coordinate system that is not in metres.

## Notes and measurements

Choose **Note**, **Line** or **Area** above the map and click. Enter, a double-click or **Done** finishes a line or an area, Backspace takes back the last point, Esc cancels. With the keyboard alone: move the map with the arrow keys and press Space to place a point in its middle. What you finish is kept with the project at once. Open it from the list in the inspector to name it, write a note or delete it.

![A line with its elevation profile, an area and a note](screenshots/1.2/map-measure.jpg)
*First 14 s of Path5 (CC BY 4.0) at Balanced, with a DTM.*

| Number | What it is |
| --- | --- |
| Length, Area, Perimeter | On the flat map, as in a drawing seen from straight above. Exact for the points you clicked |
| Along the surface, along the ground | The same line or area laid over the DSM or DTM. Heights are first averaged over 1 m, along a line or in squares, because the noise of single 5 cm cells would make everything longer. Steps and walls are therefore rounded off, and an area over the DSM includes the sides of trees and buildings only roughly |
| Not known | More than 1% of the line or area has no heights. A square metre beside a gap counts as having none. Up to 1% is taken to be like the rest |

- **How sure is this?** A size is only as good as the model's scale. With drone GPS alone that is approximate and has not been checked against surveyed distances.
- **Errors in the heights add size.** The pond in the picture is flat, but the engine's heights on water are not: it measures 808 m² flat, 822 m² along the ground and 851 m² along the surface. On water, glass and other places the engine sees badly, use the flat number.
- **The grid.** In UTM, lengths on the map differ from those on the ground by up to 0.1% (areas 0.2%), and a little more high above sea level. posEye does not correct for this. QGIS does by default, so it can show slightly different numbers; set its ellipsoid to None to compare.
- An area that spans more than about 1 km by 1 km is measured over squares larger than 1 m, which smooths it more.
- An outline that crosses itself has no clear area and cannot be kept.
- Points cannot be moved afterwards; delete the drawing and draw it again. Drawings show on the map, not in the 3D view, and running a project again does not copy them.

### Volumes

`POST /jobs/{id}/map/volume` gives the volume between a surface and a base inside an outline. Nothing is saved. The base is either a level plane at a height in metres, or the other layer: the DTM as ground under a DSM stockpile, or the DSM as surface above a DTM excavation.

| Number | What it is |
| --- | --- |
| Fill, cut, net | Cubic metres where the surface is above the base, below it, and fill minus cut |
| Area | The outline's flat area on the map, counted over the squares that have heights |
| Tolerance | Area times 5 cm. Every square could hide this much in either direction; it is a bound on the engine's noise, not an error estimate |
| Uncertainty | Area times 14 cm, the **assumed** shared error of one height. It does **not** include the engine's repeatability: on Path5, two identical runs gave 30 m outlines 293 m³ and 2,194 m³ apart in net, against 126 m³ shown (see the test below). It is not measured. It bounds a shared offset (every height wrong by the same amount, in the same direction), not random noise, which averages out over an area. The 14 cm is the measured spread of single 5 cm cells on flat ground (5 to 95 percent), used as a stand-in until a survey gives the real offset |
| Not known | More than 1% of the outline has no heights in one of the two layers |

- Both layers are read on the same 1 m squares (or larger for a very big outline), so cells of different size or offset in the two files line up.
- Each square counts by its flat area, not its slope, which is what a cut-and-fill volume means.
- Height differences under 5 cm count as nothing.
- A plane base is only as good as the project's height reference. Drone altitude that is not absolute gives heights from the take-off point, so a plane height must come from the same project.
- A volume can be kept with an area (`POST /jobs/{id}/map/annotations/{item}/volume`, removed with DELETE on the same path). One per area: keeping a new one replaces the old. Its fill, cut, net, uncertainty, surface and base go into every export: `fill_m3`, `cut_m3`, `net_m3`, `volume_uncertainty_m3`, `volume_surface`, `volume_base`.
- In the app, an area's inspector has a Volume section: choose the surface, the base, work out, then keep or discard.
- **Engine repeatability test** (Path5, first 14 s, Balanced with DTM, two identical runs): the 60 m square's net differed by 87 m³ (within the 504 m³ shown); a flat 30 m square by 293 m³ and a poor 30 m square by 2,194 m³, both far above the 126 m³ shown. The engine alone changes heights by metres in parts of the overlap; the median is about zero. Until the source of this is known, treat volumes as unreliable on uneven or poorly matched ground.
- Not done: a survey-grade uncertainty, a cut-and-fill map, comparison between two flights (site history), and any check against surveyed volumes.

### Site history

**Compare** in the viewer's header opens two finished projects of one site side by side, with the change between them in the middle. `POST /jobs/{id}/compare/{other}` gives the numbers and `GET /jobs/{id}/compare/{other}/change.png` the heatmap; nothing is saved.

![Earlier and later surface heights and the change between them, with the volume of an area](screenshots/1.2/history-compare.png)
*Two synthetic test projects made by `scripts/history/make_test_projects.py`, with a 3 m stockpile added in the later one. Not a real site.*

- **Refused, with the reason shown**: different coordinate systems, units that are not metres, cell sizes more than 2% apart (different scale), less than 100 m² of overlap, a project without a DSM, and a second surface that lines up better 1 m or more away than where it is (checked on 0.5 m squares, in both directions, with the mean height difference removed).

![A refused pair, with the reason shown above both surfaces](screenshots/1.2/history-refused.png)

- **Change**: later minus earlier on 1 m squares over the overlap. Each square is one of five classes: *unknown* (no height in one project; clear on the map), *not measured* (steep, rough or next to a gap; amber), *indeterminate* (moved less than the threshold; grey, not proof of no change), *raised* or *lowered* by at least the threshold (red or blue). Only raised and lowered squares count towards cut and fill.
- **Not measured**: ground on the earlier surface that is rough (its heights spread over 0.5 m around the mean of a 3 by 3 square, which a plane never does), and squares within 2 of a gap, are not measured. Steep but smooth ground is measured, and the change needed to count grows with the slope: the threshold, or on a slope the slope times the line-up cell of 0.5 m plus the 14 cm spread of single cells on flat ground of the repeat pair. Nothing is fitted to the pair. A change's own sides therefore count when they are large, and a small one stays indeterminate. When more than 10% of the overlap is not measured, volumes are withheld.
- **Steep ground**: an earlier version treated slopes over 0.3 m/m as not measured. That removed most false changes on the real pair, but it also dropped the sides of a 3 m stockpile on 0.7 m/m slopes from its volume, so it was replaced.
- **Stable-ground check**: on nearly level, smooth ground (under 0.1 m/m and 0.2 m spread) that should not change, no more than 1% of squares may read as changed; with fewer than 1,000 such squares the check cannot pass. A failing check makes the result **provisional**, and the app says so.
- **Measured on the real repeat pair** (two identical runs, 74,044 m² overlap on the DSM), the share of the overlap that reads as changed by 2 m or more: before any masks 7.2%; with the rough and edge masks and the slope-grown limit 2.4% (1,772 m²); with the earlier hard slope cut 0.46%. 21% is not measured, 27% has no height in one project. The stable-ground check reads 4.9%, so the result stays provisional. The rules were chosen from the mismatch they model, not to bring this figure to zero, and this pair cannot tell real change from noise on its own.
- **Water and vegetation** are the least reliable: the same pair differed by more than 1 m over 43% of its water cells, and by more than 14 cm over 90%. Read a change over water with care.
- **Known limits (beta)**: results between two flights are **provisional**: the stable-ground check does not pass on the one real repeat pair. Two identical runs of one flight still showed 2.4% of the overlap as changed by 2 m or more, and 21% is not measured. Volumes are withheld where more than 10% of the overlap is rough or next to a gap, and where the heights or the camera path disagree. A line-up is only checked within 1 m sideways, and a featureless plane cannot be placed sideways at all. No real pair of flights of one site has been tested.
- **Net volume of an unchanged site is not zero.** The same pair's mean difference is +7 cm, which is about +3,900 m³ over its overlap. Treat a single net volume as relative only, not as a measured change.
- **Line-up** is accepted when the surfaces need no shift; the rms difference is reported, and a large one means a large engine difference, not a bad line-up. The repeat pair has 1.8 m rms with no shift needed.
- **Checks**: the result lists each check with its status (coordinate system, vertical datum, cell size, overlap, line-up, height offset and tilt, camera height against GPS, missing data). A failed missing-data check withholds volumes, cut and fill, and the change GeoTIFF; a height or tilt check withholds them until the person ticks "Show volumes and the change map anyway". A project whose coordinate system names no vertical datum is marked for checking but is not withheld: both projects share one system, so their heights compare.
- **Evidence and export**: the result carries an `evidence` block with the SHA-256 of each project's DSM and every rule constant, without file paths. `GET /jobs/{id}/compare/{other}/change.tif` writes the change as a GeoTIFF: band 1 is the height change in metres (nodata where unknown), band 2 the class (0 unknown, 1 indeterminate, 2 raised, 3 lowered).
- **Areas**: each area saved in the earlier project gets its volume between the two surfaces, using the same rules as Volumes.
- Not done: any real pair of flights of one site (none is known). The threshold and the water warning come from one 14 s, water-heavy clip, not from a survey.

### Export

**Save all as**, below the list:

| Format | Coordinates | For |
| --- | --- | --- |
| GeoPackage | The project's own system, unchanged. Notes, lines and areas are separate layers | QGIS, ArcGIS and other GIS programs |
| GeoJSON | Longitude and latitude, the only system the format allows | Web maps |
| CSV | The project's own system as WKT text, with its EPSG code | Spreadsheets |

In all three, `surface` in a column name means the DSM and `ground` the DTM. `positions_from` says whether the project was placed with drone GPS or with ground control points.

**These files hold real coordinates and your notes.** The project record (`project_manifest.json`) does not mention them.

### Where they are kept

`annotations.json` in the project folder. It holds the points in the project's coordinates, the numbers, that coordinate system in full, the posEye version, the project's name and id, what its position rests on, and the SHA-256 of the height files that were measured on.

- The file is replaced in one step, so a crash leaves the previous version.
- A damaged file, one from a newer version, or one in another coordinate system is reported and never overwritten.
- New fields keep `schemaVersion`. Raise it (`annotations.py`) when a field, or the way a number is worked out, changes meaning, and convert older files in `read`.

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
- `GET /jobs/{id}/map/heights?x=&y=` gives the stored heights and the slope at one place.
- `POST /jobs/{id}/map/measure` measures a drawing, and gives the stored heights along a line. `/jobs/{id}/map/annotations` lists, adds, renames and deletes the ones that are kept (`apps/orchestrator/src/orchestrator/annotations.py`).
- GDAL and PROJ (through [rasterio](https://rasterio.readthedocs.io/)) read and convert; [Leaflet](https://leafletjs.com/) draws. GDAL may only open GeoTIFF here.
