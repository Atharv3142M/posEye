# Frame overrides

A person can leave a kept frame out of the next run, or put back a frame the filter dropped, each with a reason. The
original frame record is never changed.

## Design

- **Originals never change.** `frames.samples` is what the run decided. An override is a separate entry in the manifest's
  `overrides` list, keyed by the sample's `index`: `{index, action, reason, at}`, where `action` is `exclude` or `include`.
- **Leave out.** Only a kept frame can be left out. Its picture is removed from the run's frames before the engine is called.
- **Put back.** Only a dropped frame with a time can be put back. Extraction deletes the picture of a dropped frame, so the
  frame is taken again from the source video at its own time (`ffmpeg -ss`), and geotagged from the telemetry at that
  time, as extraction does. The file is `forced_NNNNNN.jpg`.
- **Checked before anything changes.** A run that would have fewer frames than the minimum is refused with `TOO_FEW_FRAMES`,
  before any file is removed. A put back when the source video has moved is refused with `SOURCE_VIDEO_MOVED`; a plain
  exclusion still works, because it needs no video.
- **The reason is required** (1 to 300 characters) and is stored with the override.
- **Outputs are marked out of date.** A run records the overrides it was made with (`overridesAtRun`). When the active
  overrides differ, the outputs are out of date until the project is processed again. The API reports this as
  `staleOutputs`, with the frames added and removed.
- **Run path.** Extraction applies the active overrides (`overrides_apply.apply_overrides`) before the frame record is
  written and the engine is called. The run records `engineFrames` and the geotag count after the overrides.
- **Repeats carry overrides.** A reproduced project starts with the overrides of the project it repeats.
- **Resume.** A stopped project can take overrides. Resuming before the frames were made applies them. Resuming after the
  frames were made, with overrides that changed since, is refused: the engine task would keep the old frames. Run the
  project again from the video instead.
- **Replay.** The replay shows what the last run used: a left-out frame as "Left out by you", a put-back frame as kept with
  its own picture. Changes not yet processed are not shown there.

## Routes

- `GET /jobs/{id}/overrides`: the overrides, `staleOutputs` (or null), and the number of frames a run would use.
- `POST /jobs/{id}/overrides` with `{index, reason, action}`: `action` is `exclude` (default) or `include`. Refused while the
  project is running, for a frame that is not in the record, or for the wrong kind of frame.
- `DELETE /jobs/{id}/overrides/{index}`: clear the override.

Every change is saved in `project_manifest.json` in the project folder.

## Checked

- Unit tests: the override rules, the apply step with the real ffmpeg (leave out, put back with its GPS, too-few refused
  before deletion, moved source, wrong kinds), replay rows with overrides, the service routes.
- Real engine, Path5 clip (NodeODM 3.6.2, 3 fps, low preset): a run with frame 9 left out and frame 2 put back gave 166
  frames, the same count as the baseline. The picture of frame 9 was removed, and `forced_000002.jpg` was taken at 0.33 s
  with GPS EXIF. The reproduced project finished with its orthophoto, point cloud and model.
- The desktop app opens the reproduced project and its replay shows "1 left out by you" and the put-back frame.

## Not done yet

- No viewer control. Overrides are set through the API only.
- Changing overrides does not re-run the engine by itself. The outputs are marked out of date until the project is processed
  again.
