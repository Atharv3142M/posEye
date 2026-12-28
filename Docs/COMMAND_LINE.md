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
| 5 | The projects folder is in use by the desktop app or another run. The message names the holder. |

## JSON status

With `--json`, one object is printed on stdout:

`schemaVersion` (1), `command`, `jobId`, `name`, `stage`, `percent`, `message`, `errorCode`, `error`, `frameCount`, `geotaggedFrames`, `model` (path to the GLB, or null), `projectDir`, `exitCode`.

## Projects folder lock

One writer may use a projects folder at a time. `run` takes an operating-system lock on the folder (`.posEye.lock`), and the desktop app takes the same lock when it starts. If the other program holds it, `run` exits 5 and names it. The lock is released by the operating system when the holder exits, even after a crash, so a stale file never blocks a restart.

`status` only reads. It never changes a project, so it works while a run is in progress; its JSON includes `folderInUse`.

## Cancelling

Press Ctrl+C during `run`. The project is cancelled the same way the app cancels it, and the engine's task is stopped too. The command exits 1 with `stage: cancelled`.

## Not yet

- One project at a time, as in the app. Parallel runs are not supported.
- No `resume` command yet. A project stopped by a crash is continued from the app.
- Windows packaging of the CLI is not included in the installer yet. It runs from the Python package (`pip install -e apps/orchestrator`).
