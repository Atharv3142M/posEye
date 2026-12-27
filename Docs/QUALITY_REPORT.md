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
