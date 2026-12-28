# Frame selection benchmark

## Harness tools (offline unless noted)

| Tool | What it does | Runs in CI |
| --- | --- | --- |
| `datasets.py` | Lists, checks and (with `--yes`) fetches the datasets in `datasets.json`, verified by MD5 | `test_datasets.py` |
| `fixtures/` | `synthetic-small`: 30 rendered frames as text (truth, SRT, solved cameras), good and bent runs, SHA-256 listed in `fixture.json` | `test_fixture.py` |
| `result_schema.py` | Writes the `poseye.benchmark-run` v1 provenance (command, repo SHA, NodeODM digest, input SHA-256, work size) and validates it | `test_result_schema.py` |
| `validate_gis.py` | Checks rasters (rasterio/GDAL) and GeoJSON: CRS, metre units for projected CRS, finite bounds, COG layout with `--cog` | `test_validate_gis.py` |
| `report.py` | Turns `result.json` records into a report that lists failures and counts outcomes per preset | `test_report.py` |
| `reconstruct.py` | Runs extraction and the pinned engine on one video; writes the record and the GIS check | not in CI (needs Docker and footage) |

Heavy runs are in `.github/workflows/benchmark.yml`: manual, or weekly, with a 150-minute limit. Results are uploaded as artifacts and never committed.

## Datasets

`datasets.json` lists the footage the benchmark can use: licence, attribution, the exact files with MD5 and size, and whether independent truth exists. Footage is never committed.

```bash
python scripts/benchmark/datasets.py list
python scripts/benchmark/datasets.py check <dir>                  # verify files already on disk, offline
python scripts/benchmark/datasets.py fetch path5 <dir> --yes      # download; refused without --yes; each file verified
python scripts/benchmark/test_datasets.py                          # offline unit tests, run in CI
```


Measures what posEye's frame filter does to a real reconstruction. Needs Docker, FFmpeg and the Python packages from `scripts/setup.ps1`. Keep videos and results outside the repository.

| Flight | Source | Why |
| --- | --- | --- |
| Path5 | [zenodo.org/records/17990832](https://zenodo.org/records/17990832), CC BY 4.0, `Path5.mp4` MD5 `ff40d4154bb4c6af3933cf0bc3ceaa92` | Straight pass, 13 m/s, 40 m up |
| JB3D Main_stage_III | [zenodo.org/records/22787920](https://zenodo.org/records/22787920), CC BY 4.0, `Main_stage_III.zip` MD5 `b692503f79ca5f027c4454c392889dd0` | Slow orbit with pauses, about 3 m/s, with reference camera positions |

```bash
# Seconds: replay the filter with several settings
python sweep.py Path5.mp4 Path5.srt <work> --fps 3
# Minutes to hours: extraction plus the pinned engine, then <new work>/result.json
python reconstruct.py Path5.mp4 Path5.srt <new work> --fps 3 --preset balanced
python reconstruct.py video.MP4 video.SRT <new work> --fps 3 --preset fast --reference images_30fps.txt
```

`gps.maxM` is the furthest any solved camera lies from the drone's GPS after the best fit. Check it first: the engine can report every camera aligned while part of the path is bent by 100 m. `reference.rmseM` is the distance between solved and reference cameras after the best fit of scale, rotation and position. It checks the shape of the camera path, not absolute accuracy. `holePercent` counts gaps enclosed by the orthophoto, not missing edges. Run times compare only on the same idle machine.

The engine is not repeatable: the same images gave Path5 maps of 136,000 and 193,000 m² at Fast. Repeat a setting before believing a difference. `--engine-arg=--end-with=opensfm` stops after the cameras are solved, which takes 1 to 5 minutes.

## Results: movement filter against the old dHash filter (issue 17)

3 fps, NodeODM 3.6.2, 4 CPU cores, December 2026. The old filter is in commit 614f21b. A path counts as wrong when a camera is more than 6 m from its GPS position.

Balanced, one full run each:

| Flight | Filter | Kept | Aligned | Furthest from GPS | Reference RMSE | Map area | Holes | Engine time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Path5 | old | 101 of 193 | 101 | 150 m | none | 207,000 m² | 2.0% | 36 min |
| Path5 | movement 2% | 166 of 193 | 166 | 4.0 m | none | 264,000 m² | 0.2% | 52 min |
| Orbit | old | 71 of 313 | 71 | 0.7 m | 0.20 m | 56,400 m² | 0.1% | 23 min |
| Orbit | movement 2% | 86 of 313 | 86 | 0.8 m | 0.20 m | 57,700 m² | 0.1% | 27 min |

Path5 runs with a wrong camera path, full and camera-only runs together:

| Preset | Old | Movement 2% | Movement 1% | Old at distance 2 | No filter |
| --- | --- | --- | --- | --- | --- |
| Balanced | 2 of 9 | 0 of 8 | 0 of 5 | 1 of 5 | not run |
| Fast | 5 of 5 | 5 of 9 | 2 of 5 | 1 of 6 | 1 of 5 |

- On Path5 the new filter is better, but 2 of 9 against 0 of 8 can still be chance. In the runs that went right, Balanced RMSE to GPS was 1.4 to 1.7 m, against 1.8 to 2.1 m before.
- The new Path5 map lacks 12% of the ground the old one covered. That old map is folded at the west end, where most of the difference is.
- On the orbit there is no measurable gain.
- Fast is unreliable on Path5 with every filter, and with none.
- 1% kept 187 of 193 and 159 of 313 frames. It nearly doubles the orbit for no measured gain at Balanced. 3% lost coverage on Path5.
