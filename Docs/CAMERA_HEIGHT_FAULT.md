# Camera heights can tilt away from GPS (engine fault)

## What happens

Sometimes the engine's solved camera heights do not agree with the drone's GPS altitude. Their spread is about ±3 m, while the GPS altitude of a level flight varies by a few tenths of a metre. When that happens, the whole model is shifted and tilted: in our test, two projects of the same clip differed by a 7.7 m mean offset and a slope of 41 mm/m. Heights, volumes and cut-and-fill built on that model are wrong by the same amount, and posEye does not say so.

The fault is in the engine's solution, not in posEye's extraction: the same clip gives good and bad solves in different runs.

## Evidence (NodeODM 3.6.2, Path5 14 s clip, one drone)

Standard deviation of solved camera height minus GPS altitude. The 22-frame default runs used the same options except `fast-orthophoto`; all other rows used the same report-stage settings. Good is below 0.5 m; bad is about 1.4 to 1.9 m, with a range of ±3 m.

| Option set | Frames | Runs | Good | Bad |
|---|---|---|---|---|
| Default | 30 (3 fps) | 3 | 1 | 2 |
| Default | 22 (3 fps) | 2 | 0 | 2 |
| `gps-accuracy 1` | 30 (3 fps) | 3 | 3 | 0 |
| `gps-accuracy 1` | 22 (3 fps) | 3 | 3 | 0 |
| `use-fixed-camera-params true` | 30 (3 fps) | 3 | 0 | 3 |
| `sfm-algorithm triangulation` | 30 (3 fps) | 3 | 0 | 3 |
| Default | 63 (1 fps, 64 s flight) | 1 | 1 | 0 |
| `gps-accuracy 1` | 63 (1 fps, 64 s flight) | 1 | 1 | 0 |

Frame extraction was not the cause: the 22 and 30 frame sets came from the same clip, and their EXIF GPS altitudes agree within 0.3 m.

Weaker GPS (Path5 14 s with 2 to 5 m steps and drift added; 3 runs each): the solve follows the GPS it is given. With `gps-accuracy 1` it sits closer to that given GPS (std 0.83 m, against 1.86 m for the default), but it does not come closer to the original path. Both show the injected 3 m altitude step.

## What did not help

- Fixed camera parameters (`use-fixed-camera-params`): bad in 3 of 3 runs, with a different spread.
- Triangulation (`sfm-algorithm triangulation`): bad in 3 of 3 runs.

## What did help, and its limits

`gps-accuracy 1` (the GPS prior, default 3 m) gave good solves in every run on the 14 s clip and on the full flight we ran once. It makes the solve follow the GPS more tightly. We have not shown that it is more accurate than the default against surveyed points.

Limits of this evidence:
- One drone, one 14 s clip, and one 64 s flight run once each for the default and `gps-accuracy 1`.
- No independent truth check passed: the surveyed-target clip has relative altitude only, and the reference orbit was not run.
- With a poorer GPS than this drone's (RMSE about 0.56 m here), a 1 m setting may over-constrain the solve. Not tested.

## Advice for users (general photogrammetry practice, not tested here)

- Fly crossing passes or a grid, so the cameras are constrained in more than one direction.
- If heights matter, include ground control points, or survey several points and compare them with the model before using heights or volumes.
- Check the camera heights against GPS after processing (the planned warning). Treat a spread of more than about 0.5 m as a reason to check the model before using it.

## Status

posEye does not yet check the camera heights against GPS in the app; that is the separate check in progress. No default has been changed.
