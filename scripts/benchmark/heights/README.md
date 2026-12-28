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
