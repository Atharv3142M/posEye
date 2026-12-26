# Frame selection benchmark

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

`reference.rmseM` is the distance between solved and reference cameras after the best fit of scale, rotation and position. It checks the shape of the camera path, not absolute accuracy. `holePercent` counts gaps enclosed by the orthophoto, not missing edges. Run times compare only on the same idle machine.
