"""Command line for running posEye projects without the desktop app.

The CLI uses the same JobStore pipeline as the desktop app and the API: frame extraction, SRT
geotagging, engine run, and model conversion all happen in ``orchestrator.jobs``. Only the
front end differs.

    posEye-cli run FLIGHT.mp4 [--srt FLIGHT.srt] [--preset medium] [--projects-dir DIR] [--json]
    posEye-cli status JOB_ID [--projects-dir DIR] [--json]

Exit codes (also in the JSON status, field ``exitCode``):

    0  project is ready (model written)
    1  project ended without a model (error, cancelled, or interrupted)
    2  bad arguments, or an input file is missing
    3  refused before starting: not enough free disk or memory
    4  project not found (status command)
    5  the projects folder is in use by another posEye process (the app, or another run)

Only one writer may use a projects folder at a time. ``run`` takes an operating-system lock on the
folder and exits with code 5 if the desktop app or another run holds it. ``status`` only reads and
never changes a project, so it works while a run is in progress.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Sequence, TextIO

from orchestrator import disk_estimate, projects_lock

EXIT_READY = 0
EXIT_NOT_READY = 1
EXIT_USAGE = 2
EXIT_REFUSED = 3
EXIT_NOT_FOUND = 4
EXIT_BUSY = 5

# Same thresholds as the desktop app's preflight (orchestrator.main). A test checks they match.
MIN_FREE_BYTES = 5 * 1024**3
MIN_AVAILABLE_RAM_BYTES = 2 * 1024**3

DEFAULT_PROJECTS_DIR = "posEye-projects"
SCHEMA_VERSION = 1
PRESETS = ("low", "medium", "high")


def _app_version() -> str:
    # Read the package metadata rather than importing orchestrator.main: importing main creates the app's
    # job store at its default folder as a side effect.
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("digitaltwin-orchestrator")
    except PackageNotFoundError:  # pragma: no cover - running from a source tree without installing
        return "unknown"


def _store(projects_dir: Path, *, readonly: bool = False):
    from orchestrator.jobs import JobStore

    return JobStore(projects_dir, _app_version(), readonly=readonly)


def _preflight(projects_dir: Path) -> str | None:
    """Return a reason to refuse the run, or None when there is room."""
    free = shutil.disk_usage(projects_dir).free
    if free < MIN_FREE_BYTES:
        return f"only {free / 1e9:.1f} GB is free on the projects drive; {MIN_FREE_BYTES / 1e9:.0f} GB is needed"
    try:
        import psutil

        available = psutil.virtual_memory().available
    except ImportError:  # pragma: no cover - psutil is a declared dependency
        return None
    if available < MIN_AVAILABLE_RAM_BYTES:
        return f"only {available / 1e9:.1f} GB of memory is free; {MIN_AVAILABLE_RAM_BYTES / 1e9:.0f} GB is needed"
    return None


def _status_dict(job, *, command: str, exit_code: int, project_dir: Path) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "command": command,
        "jobId": job.id,
        "name": job.name,
        "stage": job.stage,
        "percent": round(float(job.percent), 1),
        "message": job.message,
        "errorCode": job.error_code,
        "error": job.error,
        "frameCount": job.frame_count,
        "geotaggedFrames": job.geotagged,
        "model": str(job.glb_path) if job.glb_path and job.glb_path.is_file() else None,
        "projectDir": str(project_dir / job.id),
        "exitCode": exit_code,
    }


def _exit_for(stage: str) -> int:
    return EXIT_READY if stage == "ready" else EXIT_NOT_READY


def _print_result(payload: dict[str, Any], as_json: bool, out: TextIO) -> None:
    if as_json:
        print(json.dumps(payload, indent=2), file=out)
        return
    print(f"{payload['stage']}: {payload['message']}", file=out)
    if payload.get("model"):
        print(f"model: {payload['model']}", file=out)
    if payload.get("error"):
        print(f"error: {payload['error']}", file=out)
    print(f"project: {payload['projectDir']}", file=out)


def cmd_run(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    video = Path(args.video).expanduser().resolve()
    srt = Path(args.srt).expanduser().resolve() if args.srt else None
    projects_dir = Path(args.projects_dir).expanduser().resolve()

    if not video.is_file():
        print(f"error: video not found: {video}", file=err)
        return EXIT_USAGE
    if srt is not None and not srt.is_file():
        print(f"error: SRT not found: {srt}", file=err)
        return EXIT_USAGE
    if args.fps <= 0 or args.blur_threshold <= 0:
        print("error: --fps and --blur-threshold must be above zero", file=err)
        return EXIT_USAGE

    projects_dir.mkdir(parents=True, exist_ok=True)
    reason = _preflight(projects_dir)
    if reason:
        print(f"refused: {reason}. Free space or memory, then try again.", file=err)
        return EXIT_REFUSED

    disk_problem, disk_warning = disk_estimate.check_project_disk(video, args.fps, projects_dir)
    if disk_warning:
        print(f"warning: {disk_warning}", file=err)
    if disk_problem:
        print(f"refused: {disk_problem}", file=err)
        return EXIT_REFUSED

    try:
        lock = projects_lock.acquire(projects_dir, f"posEye-cli run {os.getpid()}")
    except projects_lock.ProjectsFolderBusy as exc:
        print(f"error: {exc}", file=err)
        return EXIT_BUSY
    try:
        return _run_locked(args, video, srt, projects_dir, out, err)
    finally:
        lock.release()


def _run_locked(args, video: Path, srt: Path | None, projects_dir: Path, out: TextIO, err: TextIO) -> int:
    store = _store(projects_dir)
    job = store.create(
        video,
        srt,
        args.preset,
        False,
        None,
        name=args.name or "",
        fps=args.fps,
        blur_threshold=args.blur_threshold,
    )

    worker = threading.Thread(target=store.run_job, args=(job,), name=f"posEye-cli-{job.id}")
    worker.start()
    shown = 0
    interrupted = False
    while worker.is_alive() or shown < len(job.events):
        events = list(job.events)
        for event in events[shown:]:
            if not args.quiet:
                print(f"[{event.stage}] {event.percent:5.1f}% {event.message}", file=err, flush=True)
        shown = len(events)
        if not worker.is_alive():
            break
        try:
            time.sleep(0.5)
        except KeyboardInterrupt:
            # Ctrl+C: cancel the project the same way the app does (the engine task is stopped too),
            # then let the worker finish and record the cancellation.
            if not interrupted:
                interrupted = True
                print("cancelling (Ctrl+C again will not speed this up; wait for the engine to stop)", file=err, flush=True)
                store.cancel(job)
    worker.join()

    code = _exit_for(job.stage)
    payload = _status_dict(job, command="run", exit_code=code, project_dir=projects_dir)
    _print_result(payload, args.json, out)
    return code


def cmd_status(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    projects_dir = Path(args.projects_dir).expanduser().resolve()
    if not (projects_dir / args.job_id / "job.json").is_file():
        print(f"error: no project {args.job_id} in {projects_dir}", file=err)
        return EXIT_NOT_FOUND
    job = _store(projects_dir, readonly=True).get(args.job_id)
    if job is None:
        print(f"error: no project {args.job_id} in {projects_dir}", file=err)
        return EXIT_NOT_FOUND
    code = _exit_for(job.stage)
    payload = _status_dict(job, command="status", exit_code=code, project_dir=projects_dir)
    payload["folderInUse"] = projects_lock.is_held(projects_dir)
    _print_result(payload, args.json, out)
    return code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="posEye-cli",
        description="Run posEye projects from the command line, using the same pipeline as the app.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="create a project from a video and run it to completion")
    run.add_argument("video", help="drone video file")
    run.add_argument("--srt", help="SRT telemetry file for the video")
    run.add_argument("--preset", choices=PRESETS, default="medium", help="processing preset (default: medium)")
    run.add_argument("--name", help="project name (default: the video's file name)")
    run.add_argument("--fps", type=float, default=3.0, help="frames per second to extract (default: 3)")
    run.add_argument("--blur-threshold", type=float, default=40.0, help="drop frames blurrier than this (default: 40)")
    run.add_argument("--projects-dir", default=os.environ.get("DT_JOBS_DIR", DEFAULT_PROJECTS_DIR),
                     help=f"folder for projects (default: $DT_JOBS_DIR or ./{DEFAULT_PROJECTS_DIR})")
    run.add_argument("--json", action="store_true", help="print the final status as JSON on stdout")
    run.add_argument("--quiet", action="store_true", help="do not print progress lines")
    run.set_defaults(handler=cmd_run)

    status = sub.add_parser("status", help="show a project's state")
    status.add_argument("job_id", help="project id printed by run")
    status.add_argument("--projects-dir", default=os.environ.get("DT_JOBS_DIR", DEFAULT_PROJECTS_DIR))
    status.add_argument("--json", action="store_true", help="print the status as JSON on stdout")
    status.set_defaults(handler=cmd_status)
    return parser


def main(argv: Sequence[str] | None = None, *, out: TextIO | None = None, err: TextIO | None = None) -> int:
    out = out or sys.stdout
    err = err or sys.stderr
    args = build_parser().parse_args(argv)
    return args.handler(args, out, err)


def run() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    run()
