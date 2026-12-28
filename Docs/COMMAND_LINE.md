# posEye command line (`posEye-cli`)

`posEye-cli` runs a project without the desktop app. It uses the same pipeline as the app: frame extraction, SRT geotagging, the NodeODM run, and model conversion. It works offline apart from the processing engine, which runs locally (NodeODM in Docker, or the URL in `NODEODM_URL`).

## Examples

```bash
# Run a flight to a model, with progress on stderr
posEye-cli run flight.mp4 --srt flight.srt --preset medium --projects-dir ./posEye-projects

# The same run, with the final status as JSON on stdout (for scripts)
posEye-cli run flight.mp4 --srt flight.srt --projects-dir ./posEye-projects --json --quiet

# Check a project later
posEye-cli status 3f9c1ab20d4e --projects-dir ./posEye-projects --json
```

Set `NODEODM_URL` to use an engine other than `http://127.0.0.1:3000`.

## Exit codes

| Code | Meaning |
|------|---------|
| 0 | Project is ready and the model was written. |
| 1 | Project ended without a model (error, cancelled, or interrupted). The JSON `errorCode` and `error` say why. |
| 2 | Bad arguments, or the video or SRT does not exist. |
| 3 | Refused before starting: less than 5 GB free on the projects drive, or less than 2 GB of memory available. |
| 4 | `status`: no project with that id in the folder. |

## JSON status

With `--json`, one object is printed on stdout:

`schemaVersion` (1), `command`, `jobId`, `name`, `stage`, `percent`, `message`, `errorCode`, `error`, `frameCount`, `geotaggedFrames`, `model` (path to the GLB, or null), `projectDir`, `exitCode`.

## Caution: projects folder

Use a projects folder that no running posEye app uses. When a job store starts, it marks unfinished projects in its folder as interrupted. Pointing the CLI at the app's folder while the app is running would make the app's active project look interrupted. The default is `./posEye-projects`, not the app's `.jobs`.

## Not yet

- One project at a time, as in the app. Parallel runs are not supported.
- No resume command; a stopped run is continued from the app, or by `posEye-cli status` plus the app's resume.
- Windows packaging of the CLI is not included in the installer yet. It runs from the Python package (`pip install -e apps/orchestrator`).
