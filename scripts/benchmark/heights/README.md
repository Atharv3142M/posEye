# Camera height benchmark

Checks whether the engine's solved camera heights agree with the drone's own GPS altitude, and records each run in a machine-readable form. Background: `Docs/CAMERA_HEIGHT_FAULT.md`.

It needs only Python with numpy. It reads files that a run already produced; it runs no engine.

```bash
python scripts/benchmark/heights/score_heights.py <manifest.json> --data-root <dir> --out <results.json>
python scripts/benchmark/heights/test_score_heights.py     # unit tests
```

## What it measures

For each solved camera, `residual = translation z (shots.geojson) - abs_alt interpolated at capture_time (SRT)`. Per run it reports the camera count, how many fall inside the telemetry span, median, std, min and max, and a label:

- `GOOD` if the std is below 0.5 m (the rule in `CAMERA_HEIGHT_FAULT.md`)
- `BAD` otherwise
- `NO_DATA` if no camera falls inside the telemetry span

`truthChecked` is always `false` in the output. This measures agreement with GPS, not accuracy. A run can agree with GPS and still be wrong.

## Dataset manifest (`poseye.height-benchmark-manifest`, version 1)

```json
{
  "schema": "poseye.height-benchmark-manifest", "schemaVersion": 1,
  "dataset": {"name": "...", "source": "...licence and DOI...", "truthAvailable": false},
  "runs": [
    {"id": "pv-p-gps1-1", "folder": "prev-p-gps1-1-GOOD-std0.07", "clip": "path5-14s",
     "frames": 30, "options": ["gps-accuracy 1"], "family": "prevention test (fast-orthophoto)",
     "claimedLabel": "GOOD"}
  ]
}
```

- `folder` is relative to `--data-root`. It must hold `shots.geojson` and `telemetry.srt`.
- `options` lists only the engine options that differ from the family's common settings.
- `family` keeps runs with different common settings apart. The two existing families differ in `fast-orthophoto`.
- `claimedLabel` is optional. When set, the output says whether the computed label agrees.

The output (`poseye.height-benchmark-results`, version 1) has `runs`, and `groups` keyed by family, clip, frame count and options.

## Existing evidence: `manifest-path5-existing.json`

23 solves of Path5 (zenodo 17990832, CC BY 4.0), built from the files already in the project folder `v1.2-check/`. No engine was run for this.

| Family | Clip, frames | Options | GOOD / BAD |
| --- | --- | --- | --- |
| height runs | 14 s, 22 | defaults | 1 / 2 |
| height runs | 14 s, 30 | defaults | 1 / 2 |
| prevention | 14 s, 22 | gps-accuracy 1 | 3 / 0 |
| prevention | 14 s, 30 | defaults | 1 / 2 |
| prevention | 14 s, 30 | gps-accuracy 1 | 3 / 0 |
| prevention | 14 s, 30 | use-fixed-camera-params | 0 / 3 |
| prevention | 14 s, 30 | sfm-algorithm triangulation | 0 / 3 |
| prevention | 64 s, 63 at 1 fps | defaults | 1 / 0 |
| prevention | 64 s, 63 at 1 fps | gps-accuracy 1 | 1 / 0 |

Each folder label from its name was recomputed from its files, and all 23 agree.

What this supports and what it doesn't:

- Consistency with GPS differs by setting. At 30 frames, 2 of 6 default runs were GOOD (the same frames gave GOOD in one run and BAD in another), 3 of 3 `gps-accuracy 1` runs were GOOD, and the fixed-parameter and triangulation options were BAD in all 6 runs.
- The `gps-accuracy 1` runs are repeats on one clip, so they are not independent evidence across flights.
- None of this shows that a setting is closer to the true path. The 14 s and 64 s clips have no reference poses here, and the surveyed-target clip gives relative altitude only.
- The 64 s clip has one run per setting, so it can't show a difference.

## Not yet done

- **Engine runs.** Needs `Path5.mp4` (zenodo 17990832) and, for the reference check, JB3D `Main_stage_III` (zenodo 22787920). Both hosts are outside this cloud environment's network allowlist, so the videos can't be fetched from there yet.
- **Truth.** Add a reference-pose dataset to the manifest with `truthAvailable: true` and an alignment step, the same way `scripts/benchmark/reconstruct.py` reports `reference.rmseM`. This is the only check that can say whether `gps-accuracy 1` is closer to the true path.
- **Surveyed targets.** The zenodo 23249633 clip gives relative altitude only, so it can't check height yet.

## Synthetic flights with known camera positions

`synthetic_flights.py` renders nadir images of a textured terrain (flat, or mixed relief) along a 30-frame straight line, with EXIF GPS from the true pose plus controlled noise. These are rendered images, not real footage. `run_matrix.sh` runs the pinned engine on each set, twice per setting, and scores each run two ways:

- **Unaligned** (the main result): the engine's own topocentric frame (east, north, up from its reference point) against the true positions. It reports offset, RMSE, vertical tilt (mm per m along the track) and scale.
- **Aligned** (shape only): one similarity transform fitted to the true positions. It hides offset, tilt and scale, so it is reported only as a check on the path shape.

Results (16 engine runs: 2 terrains x 2 GPS noise levels (0 and 1.5 m) x 2 settings (defaults and `gps-accuracy 1`) x 2 repeats). Values are the two repeats, which agree closely:

| Terrain | GPS noise | Settings | Offset, mean (m) | Unaligned RMSE 3D (m) | Vertical tilt (mm/m) | Scale |
| --- | --- | --- | --- | --- | --- | --- |
| flat | 0 | defaults | ~0.002 | 0.003 to 0.007 | 0.03 to 0.05 | 1.000 |
| flat | 0 | gps-accuracy 1 | ~0.001 | 0.002 | 0 | 1.000 |
| flat | 1.5 | defaults | (0.17, 0.28, 0.14) | 0.58 | 0.28 to 0.29 | 0.992 |
| flat | 1.5 | gps-accuracy 1 | (0.17, 0.28, 0.14) | 0.60 | 2.10 | 0.991 |
| mixed | 0 | defaults | ~0.002 | 0.033 to 0.056 | -0.19 to 0.04 | 1.000 |
| mixed | 0 | gps-accuracy 1 | ~0.001 | 0.021 to 0.023 | 0 | 1.000 |
| mixed | 1.5 | defaults | (0.16, 0.28, 0.14) | 0.60 to 0.61 | 3.3 to 3.4 | 0.991 |
| mixed | 1.5 | gps-accuracy 1 | (0.17, 0.28, 0.14) | 0.61 | 3.4 | 0.991 |

What this supports, with run counts:

- With 1.5 m GPS noise, both settings solve about 0.3 m away from the true positions, with a 0.6 m 3D error, and a scale 0.9% low, in every run (8 runs). The offset is the same for both settings, so `gps-accuracy 1` does not remove it.
- The aligned shape error was 3 to 12 cm in the same runs, which is why an aligned check alone would have looked good. The 1.5 m noisy `gps-accuracy 1` runs show a 10 to 12 cm shape error, against 3 to 4 cm for defaults (4 runs).
- With clean GPS, both settings are within about 2 cm of truth in every run (8 runs). `gps-accuracy 1` was slightly better on mixed terrain (2 cm against 3 to 6 cm, 2 runs each).
- Repeats agreed within about 1 mm, so the engine was repeatable on these images. Real flights were not.
- No run here reproduced the bad mode seen on real footage (solved heights off by about 1.7 m). The synthetic textures are too easy, so this study does not show that the real fault is absent.

Synthetic results do not change the default. They can only justify a change after real footage agrees.

An earlier version of this study had a conversion error in the GPS coordinates: it used 110,574 m per degree of latitude where the correct value at this latitude is about 111,412 m. That made the scenes about 0.75% out of scale. The runs were redone after the fix, and the old runs are not used.

## Real footage

Three datasets, all run with the pinned engine and the prevention-test options. Results and run counts are in `/mnt/project-files/v1.2-check/height-benchmark/real-p4rtk` and `real-path5`.

- **Phantom 4 RTK, first 60 s (zenodo 23249633, 9 surveyed GCPs).** `prepare_p4rtk.py` geotags 60 frames from RTK. `score_p4rtk_gcp.py` compares the model's height at each GCP with its surveyed Z, after one fitted datum offset. 4 runs (2 defaults, 2 gps-accuracy 1): all 9 GCPs used. The two settings agree (scatter 14.1 to 14.4 cm, tilt 28 to 30 mm/m east). Neither is closer to the surveyed field.
- **Path5, first 14 s (zenodo 17990832, no surveyed truth).** `prepare_path5.py` geotags 28 frames at 2 fps from the SRT. `score_path5.py` compares camera height with the SRT absolute altitude and measures repeatability. 8 runs (4 each). Defaults: vertical RMSE 1.86 to 1.87 m in every run (the bad mode). gps-accuracy 1: 0.131 to 0.133 m in every run.
- The east RMSE of about 0.57 m is the same in every run of both settings and probably comes from a frame-to-SRT timing mismatch. It is not used as evidence.

Neither real dataset has a truth for the vertical error, so the Path5 result shows agreement with GPS, not which setting is closer to the true heights. The P4 GCPs are the only surveyed check, and they show no difference.
