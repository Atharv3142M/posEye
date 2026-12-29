# Quality summary

A finished project can be summarised on one page: **Export > Quality summary** saves `<name>_quality.html`, which opens in any browser and needs no connection. The same numbers are at `GET /jobs/{id}/quality` as JSON, and at `GET /jobs/{id}/assets/quality.json`.

The engine's own **Quality report** (PDF) is a different file. It is still exported as before.

## What is in it

| Section | Source | What it tells you |
|---|---|---|
| Warnings | Everything below | What to check before using the model |
| Processing | `job.json`, `project_manifest.json` | Preset, engine version and image, processing time, how many times the project was resumed |
| Frames | Frame record and the map's positions | Sampled, kept and rejected by reason, how many the engine placed |
| Cameras | `cameras.json`, `shots.geojson` | Camera models, how many frames each covers, and the lens values the engine estimated |
| Camera to GPS | Map positions | Median, 95th percentile and largest distance between each solved camera and its GPS position |
| Coverage | Orthophoto alpha band | Area with a picture, and its share of the bounding rectangle |
| Accuracy at checkpoints | Checkpoints, see [GEOREFERENCING_AND_ACCURACY.md](GEOREFERENCING_AND_ACCURACY.md#54-checking-a-model-against-independent-points) | Error at points the engine never got |
| Files | Manifest | Name, size and SHA-256 of each export |

## Warnings and their limits

- **Cameras beyond 6 m from GPS.** The frame benchmark ([scripts/benchmark](../scripts/benchmark/README.md)) counts a camera further than this as a bent path. It is a rule of thumb from one flight, not a guarantee. Camera positions near GPS do not prove the model is right either.
- **No checkpoints.** Nothing independent checks the model.
- **Fewer than 30 checkpoints.** The result is an indication only, as mapping standards ask for 30.
- **Engine did not report GCP residuals** after a GCP file was submitted.
- **Frames with GPS the engine did not place.**
- **No position on Earth.** Distances are in model units.

## What it does not do

- **No score.** An overall grade would hide what each number rests on.
- **No calibration claim.** The lens values are the engine's estimates from the same frames, not a lab calibration.
- **No resource numbers beyond time.** Peak memory is not recorded per project.
- **Coverage is not hole-free.** The alpha band marks empty pixels, not gaps the engine filled in.

## Measurement eligibility

The `measurementEligibility` section of the quality report (`orchestrator/eligibility.py`, schema `poseye.measurement-eligibility`) gives one status each for distances, areas and volumes:

| Status | When |
|---|---|
| `relative` | No position on Earth. Values are in model units. |
| `invalid` | A known fault withholds metric values: camera heights disagree with GPS altitude, or more than 10% of cameras lie beyond the GPS drift limit. |
| `georeferenced-unverified` | Placed on Earth, but no checkpoint check, fewer than 30 checkpoints, no vertical error, or sparse picture coverage (volumes only). |
| `checkpoint-validated` | Placed on Earth and at least 30 independent checkpoints with a vertical error. It states what was measured for this project only, not a general accuracy. |

`overall` is the least supported status of the three. `reasons` says why each limit applies. `checkpointError` repeats the independent checkpoint residuals. No percentage or "survey-grade" label is given.

Withholding is enforced on the server. When a kind is `invalid`, its precise numbers are not returned or kept: distance and area drawings in `/map/measure` and `/map/annotations` lose their numbers (the drawing stays, marked `withheld`), a volume request or save returns 409, and the `measurements.*` exports leave those numbers out. Relative and unverified numbers stay viewable and exportable.

`checkpoint-validated` needs more than the count. Each limit below is a first version chosen by posEye, not a published standard. They will be revised when real projects show where they are wrong.

- **Minimum count, 30 independent checkpoints.** This is the count the ASPRS 2023 accuracy standard asks for, so that the error figures rest on a usable sample. Fewer is reported as an indication only.
- **Spread, at least three sides of the checkpoints' own centre.** A cluster in one corner says little about the rest of the site. A project whose checkpoints were recorded without their places cannot be judged this way, so it keeps the lower status and says so.
- **Outliers, more than 3 times the median 3D error and at least 5 cm.** The checkpoints that fit this rule are named in the report and the reasons. They are not removed from the figures.
- **Camera-height check.** Without it, from the solved cameras or the project's own record, nothing is validated.

The height reference is stated only when the survey's coordinate system names one (a compound system such as EPSG:32632+5773). Otherwise the report says it is unknown. The app does not show this yet.

The height reference and any "could not be checked" reason are shown in the app's measurement status, and the height reference is shown beside the heights of a selected place.

Not tested: the native save dialog has not been tried in the installed app.

Not done: a per-output status on the map and in the orthophoto and point cloud downloads; the residual outlier list and the spatial spread of checkpoints.

## Capture preflight (pipeline, not yet in the app)

`pipeline/capture_check.py` turns numbers that are already measured into warnings, each with its threshold: a short flight (under 20 s), a variable frame rate, missing telemetry or positions, a GPS gap over 5 s, more than 30% of sampled frames below the sharpness threshold, and more than half of the frame pairs moving less than 2% of the frame width. A check with too few samples is `unknown`, never `ok`. Every result says it is a heuristic on the sampled frames, not a prediction of the reconstruction. Thresholds are in the module, and `CHECK_VERSION` changes when a verdict could change.

Not done: taking the sample from a real video, the API endpoint, the app screen, and the override with a recorded reason.

## Real clips: what has been through the app

- The licensed zenodo 23249633 clip (surveyed targets, CC BY 4.0) was run directly through the engine, not through the app. It has no project manifest, so it is not used as an evidence-page test.
- The only finished app project with a real video is the first 14 s of Path5 (zenodo 17990832), made at the high preset with default settings. Its manifest records the video's SHA-256 and a camera-height warning (spread 1.847 m across 30 cameras), so the report withholds metric values. That is the intended result for this project.
- A GPS-accuracy-1 retry of the same project is still running and is not yet recorded here.
