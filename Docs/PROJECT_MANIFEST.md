# Project manifest

Each project folder holds `project_manifest.json`: what went in, which choices were made, and what came out. Use it to check where a result came from, to compare two runs, or to run a project again. In the app: **Export > Project record**, and **Run again and compare** in the inspector.

`job.json` stays the app's own state file. The manifest is the part made to be kept and shared.

## What is in it

| Section | Content |
|---|---|
| `schema`, `schemaVersion` | `poseye.project-manifest`, currently 1 |
| `recordedBy` | `run`: written while the project was processed. `earlier version`: made later from `job.json`; anything never recorded is `null` |
| `reproduces` | Id of the project this one repeats, or `null` |
| `resumes` | Each time the project was resumed: when, from which step (`queue`, `frames`, `engine`, `archive`), and the posEye version. When there are any, `status.processingSeconds` covers only the last attempt |
| `inputs.video` | File name, size, SHA-256, size in pixels, rotation, creation time, time base, start, frame count, average frame rate, and whether the rate varies. Read from the packets, not from rounded text |
| `inputs.telemetry` | File name, size, SHA-256, parser and its version, entries, positions, first and last position time, longest gap, altitude references, entries with a clock time, decimals of the coordinates |
| `groundControl` | SHA-256, coordinate system and counts of the submitted GCP file. No points |
| `checkpoints` | The same for the submitted checkpoints, which the engine did not get. No points |
| `settings` | Quality, sampling rate, blur and movement limits, JPEG quality, masks |
| `software` | posEye, Python, OpenCV and FFmpeg versions, platform, telemetry parser and frame filter versions |
| `engine` | Engine version, image digest, options sent, and options the engine says it accepted |
| `frames` | Counts, and every sampled frame: time, sharpness, movement, `outcome` (`kept`, `blurred`, `little-movement`, `unreadable`). Kept frames also have the file name, SHA-256 and how a position was matched |
| `outputs` | Name, size and SHA-256 of each exported file and of the engine's `all.zip` |
| `result` | Coordinate system, units, scale basis, vertex and triangle counts. `checkpointError`: count, RMS and largest error at the checkpoints |
| `status` | Final stage, error code and message, and when each stage began |

A frame's `position` is `matchedExact` (inside an entry; from parser version 2 on, interpolated towards the next one), `matchedInterpolated` (in a gap of up to 2 s), `nearest`, or the reason it has none: `outOfCoverage`, `invalidCoordinates`, `rejectedOffset`. `altitudeReference` repeats the drone's own label. The file does not say which vertical datum "absolute" means, so `verticalDatum` stays `null`.

## Before you share one

It has no coordinates and no folder paths; the profile folder is removed from error messages. It does have **the project name, file names, capture times, the coordinate system (a UTM zone shows the region) and your Windows version**.

## Comparing and repeating

`GET /jobs/{id}/compare/{other}` answers for each group: same, different, or not recorded. A missing record is never counted as "same". File names, times and `all.zip` (it stores its packing time) are ignored.

`POST /jobs/{id}/reproduce` makes a new project from the same files and settings. It stops with `INPUT_CHANGED` before extracting if the video or telemetry has a different hash. It uses the installed posEye and engine, so after an update the comparison shows those as different.

The frames should be identical. **The model may not be**: the engine can give different results from identical input. See the [benchmark](../scripts/benchmark/README.md).

## Resuming

`POST /jobs/{id}/resume` continues a stopped project in place. Starting again is something else: it makes a new project from the video. `resumeFrom` in the job answer says which step is offered, or `null` when only starting again is possible.

`checkpoint` in `job.json` holds what is needed to prove earlier work is unchanged. The service tries, in this order:

| Step | Reused when |
|---|---|
| `archive` | `all.zip` has the recorded size and SHA-256 |
| `engine` | The engine still has the task, it has not failed or been cancelled, and this version would send the same options. An engine that does not answer stops the resume; nothing is sent twice |
| `frames` | The frame list and every frame and mask have their recorded SHA-256, no file was added or removed, and the submitted GCP and checkpoint files are unchanged |
| `queue` | The project had not started |

In every case but `queue`, the settings, `PARSER_VERSION` and `FILTER_VERSION` must be the ones the frames were made with, and a video or telemetry file that is present must have its recorded hash. A missing one is accepted, because the frames made from it are checked. If nothing can be reused the project stops with `INPUT_CHANGED` or `CHECKPOINT_CHANGED`.

Limits: extraction itself has no checkpoint; a reconstruction that was cancelled or failed begins again; the engine deletes finished work after two days; starting another project stops unfinished engine work of a stopped one. Projects run one at a time, in the order they were added, because the engine itself runs one task at a time by default (`maxParallelTasks: 1` in NodeODM 3.6.2) and running two at once has not been measured against memory and disk.

## Rules for changes

- Raise `CHECKPOINT_VERSION` (`jobs.py`) when an older checkpoint can no longer be trusted.

- The file is replaced in one step, so a crash leaves the previous version. A manifest that cannot be written is logged and never stops a run.
- New fields keep `schemaVersion`. Unknown fields are preserved.
- Raise `SCHEMA_VERSION` when a field changes meaning or goes away, and convert older files in `read_project_manifest`.
- A damaged file, or one from a newer version, is reported and never overwritten.
- Raise `PARSER_VERSION` (`srt.py`) or `FILTER_VERSION` (`filters.py`) when the same input could give a different result.

## Checking a project folder offline

`python -m orchestrator.verify <project folder>` reads `project_manifest.json` and compares every recorded export (`model.glb`, `all.zip`, orthophoto, DSM, DTM, point cloud, report) with the file in the folder, by size and SHA-256. It prints JSON with one status per output: `ok`, `missing`, or `modified` (with the reason). It writes nothing and needs no engine or network.

Exit codes: `0` all recorded outputs are present and unchanged; `1` at least one is missing or modified; `2` no manifest, a damaged one, or one from a newer posEye, so nothing can be said.

Not checked yet: the video and telemetry inputs, which can live outside the project folder. Their hashes are in the manifest.

## Sharing a project record

`orchestrator/bundle.py` writes `posEye-project-record.zip`: the manifest, the offline check (`verify`) and a `bundle.json` that lists which details were removed. Four kinds of detail are removed unless kept: `names` (project and file names, each frame's image name, and the notes and reasons the person wrote), `times` (creation, start, end, stage and resume times, the video's creation time, and each frame's time in the video), `place` (the coordinate system), and `sensors` (altitude labels, camera models, and the computer's operating system). Hashes always stay. Images, point clouds, coordinates and folder paths are never included. `preview()` lists the removed paths before anything is written. The bundle code is tested; the app does not yet offer it, so there is no consent screen.
