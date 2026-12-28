# Flight replay

The replay shows every frame of a finished project in step with the flight: which frames the engine was given, which were
left out and why, and where each one was taken on the flight path. It only reads what the run recorded. Nothing is
recomputed, and no frame is added or removed.

## What it shows

- A strip with one cell per extracted frame, coloured by outcome: kept, too blurry, barely moved, unreadable.
- A time scrubber. Dragging it, or clicking the strip, moves to the nearest frame.
- For the frame at that time: its outcome and the reason, its sharpness and movement (as recorded), and its position.
- For a kept frame, its picture (the copy the engine received). Pictures of dropped frames are not kept, because the
  raw frames are deleted after the frame filter runs, so a dropped frame has its time, reason and place only.
- Previous and next kept frame buttons, and "Show on map and in 3D". With "Follow on map" on, the map and 3D view move
  to the frame as you scrub. Both use the same selection as clicking a frame on the map.

## Positions

- A kept frame has the camera the engine placed (`shots.geojson`, project coordinates).
- Any frame, kept or dropped, has its place on the flight path: the telemetry sample at its time, within the same 1.5 s
  tolerance extraction uses. Frames outside the telemetry have no place.
- A project without a position on Earth (`is_georeferenced` false) shows time and outcome only. Nothing is placed on the
  map or in 3D, and the panel says so.
- A project with no telemetry copy shows the engine's camera positions for kept frames only.

## Where it lives

- Backend: `apps/orchestrator/src/orchestrator/replay.py`. Routes `GET /jobs/{id}/replay` and
  `GET /jobs/{id}/replay/frames/{name}` in `main.py`. The picture route serves only names extraction gives kept frames.
- Frontend: `components/FlightReplay.tsx` and `utils/replay.ts`. In the viewer it sits under the map in map view, closed by
  default so the map keeps its height and can be opened from its heading, and as a dock over the 3D view, open. It works in both modes because the selection is shared.
- Requires a finished project (`stage == ready`). A project made before frame records existed has no replay.

## Not done yet

- Playing the original video. The video file stays where it was recorded, and reading it needs the path allowlist.
- Pictures of dropped frames, which are deleted after filtering.
- The dock covers the lower half of the 3D view while it is open. Its heading collapses it.
