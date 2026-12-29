from __future__ import annotations

import logging
import shutil
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.errors import ExtractCanceledError, ExtractError, PipelineError

from orchestrator import checkpoints
from orchestrator.convert import ConvertError
from orchestrator.gcp import (
    CHECK_FILE_NAME,
    GCP_FILE_NAME,
    MANIFEST_NAME,
    MAX_GCP_BYTES,
    GcpValidation,
    read_manifest,
    validate_gcp_file,
)
from orchestrator.job_model import TERMINAL_STAGES, Job, ResumeConflict
from orchestrator.nodeodm import NodeODMError

logger = logging.getLogger("orchestrator.jobs")


class JobWorker:
    def run_job(self, job: Job) -> None:
        self._run_worker(job, self._extract_and_continue)

    def claim_resume(self, job: Job) -> None:
        """Put a stopped project back in the line, exactly once. The caller must start run_resumed in a worker."""
        with self.lock:
            worker = self._workers.get(job.id)
        if worker and job.stage in TERMINAL_STAGES:
            worker.join(5)  # it reports the end before it has written the last records
        with self._deletion_lock:
            point = self.resume_point(job)
            if self.get(job.id) is not job or self.is_worker_running(job.id) or point is None:
                raise ResumeConflict("This project cannot be resumed. Start it again from the video.")
            now = datetime.now(timezone.utc).isoformat()
            job.resumes.append({"at": now, "from": point, "poseye": self.app_version})
            job.canceled = False
            job.error = job.error_code = None
            job.started_at = job.failed_at = job.cancelled_at = job.completed_at = None
            job.duration_s = job.duration_seconds = 0.0
            with self.lock:
                # The only way out of a terminal stage: a deliberate request, never a late worker event.
                job.stage, job.percent = "queued", 0
                job.stage_history.append({"stage": "queued", "at": now})
            self._emit(job, "queued", 0, "Resuming")

    def run_resumed(self, job: Job) -> None:
        self._run_worker(job, self._extract_and_continue if job.resumes[-1]["from"] == "queue" else self._continue_from_checkpoint)

    @staticmethod
    def _engine_files(job: Job) -> list[Path]:
        """What the engine gets besides the frames: the control points, if any. Never the checkpoints."""
        return [job.work_dir / GCP_FILE_NAME] if job.gcp.get("status") == "submitted" and job.gcp.get("pointCount") else []

    def resume_with_gcp(self, job: Job) -> None:
        """Submit the staged frames plus the accepted gcp_list.txt. Never re-extracts."""
        self._run_worker(job, self._submit_staged_with_gcp)

    def _pause_for_gcp(self, job: Job, _start: float) -> None:
        job.gcp = {"status": "awaiting", "framesDir": str(job.frames_dir), "frameCount": job.frame_count}
        if job.canceled:
            self._finish_cancel(job, _start, "Canceled while staging frames for GCPs")
            return
        self._emit(
            job,
            "awaiting_gcp",
            36.0,
            f"Paused: {job.frame_count} frames ready. Mark the surveyed points on them, then submit the points to continue.",
        )

    def _submit_staged_with_gcp(self, job: Job, _start: float) -> None:
        if job.canceled:
            self._finish_cancel(job, _start, "Canceled before GCP submission")
            return
        job.frames_dir = job.work_dir / "extract" / "frames"
        self._reconstruct(job, _start, self._engine_files(job))

    @staticmethod
    def _take_points(job: Job, path: Path, manifest: dict[str, Any], role: str) -> tuple[GcpValidation, Path | None]:
        """Copy an operator's file into the project and validate the copy, so the bytes checked are the bytes used."""
        what = "GCP file" if role == "control" else "Checkpoint file"
        if path.suffix.lower() != ".txt":
            return GcpValidation(errors=[f"{what} must be a .txt file."]), None
        if not path.is_file():
            return GcpValidation(errors=[f"{what} not found: {path}"]), None
        if path.stat().st_size > MAX_GCP_BYTES:
            return GcpValidation(errors=[f"{what} is larger than {MAX_GCP_BYTES // 1024} KiB."]), None
        candidate = job.work_dir / f"{role}_candidate.txt"
        try:
            shutil.copyfile(path, candidate)
        except OSError as exc:
            return GcpValidation(errors=[f"Cannot read {what}: {exc}"]), None
        return validate_gcp_file(candidate, manifest, role), candidate

    @staticmethod
    def _check_accuracy(job: Job, unpacked: Path) -> dict[str, Any]:
        """Compare the finished reconstruction with the checkpoints. A failure is reported and never costs the user the model."""
        try:
            manifest, problem = read_manifest(job.work_dir / "extract" / MANIFEST_NAME)
            if manifest is None:
                raise checkpoints.CheckpointError(f"The marks cannot be used: {problem}.")
            points = {}
            for role, name, record in (("checkpoint", CHECK_FILE_NAME, job.gcp["check"]), ("control", GCP_FILE_NAME, job.gcp)):
                if role == "control" and not record.get("pointCount"):
                    continue
                found = validate_gcp_file(job.work_dir / name, manifest, role)
                if not found.ok or found.summary["sha256"] != record["sha256"]:
                    raise checkpoints.CheckpointError(f"{name} is missing or has changed since it was submitted.")
                points[role] = (record["crsHeader"], found.points)
            sizes = {f["name"]: (f["width"], f["height"]) for f in manifest["files"]}
            return checkpoints.compare(unpacked, sizes, *points["checkpoint"], *points.get("control", ()))
        except Exception as exc:
            if not isinstance(exc, checkpoints.CheckpointError):
                logger.exception("The checkpoints of job %s could not be compared", job.id)
            reason = str(exc) if isinstance(exc, checkpoints.CheckpointError) else "The comparison failed. The log has the details."
            return {"checkpoints": None, "checkpointValidation": "failed", "checkpointReport": {
                "submitted": job.gcp["check"]["pointCount"], "points": [], "warnings": [], "problem": reason}}

    def _run_worker(self, job: Job, body) -> None:
        with self.lock:
            if job.id in self._workers and self._workers[job.id].is_alive():
                raise RuntimeError(f"A worker is already running for job {job.id}")
            self._workers[job.id] = threading.current_thread()

        _start = time.monotonic()
        try:
            with self.lock:
                self._line.append(job.id)
            try:
                while ahead := self._line.index(job.id):
                    self._emit(job, job.stage, job.percent, f"Waiting for {ahead} other project{'s' if ahead > 1 else ''} to finish")
                    if job.canceled:
                        self._finish_cancel(job, _start, "Canceled before processing began")
                        return
                    time.sleep(0.25)
                _start = time.monotonic()
                if not job.started_at:
                    job.started_at = datetime.now(timezone.utc).isoformat()
                    self.persist(job)
                body(job, _start)
            finally:
                with self.lock:
                    self._line.remove(job.id)
        except (ExtractCanceledError, ):
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            job.cancelled_at = datetime.now(timezone.utc).isoformat()
            self._emit(job, "cancelled", job.percent, "Job canceled by operator")
        except (ExtractError, PipelineError, NodeODMError, ConvertError) as exc:
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            if job.canceled:
                job.cancelled_at = datetime.now(timezone.utc).isoformat()
                self._emit(job, "cancelled", job.percent, "Job canceled by operator")
                return
            error_code = getattr(exc, "code", None) or "NODEODM_FAILED"
            job.error = self._enrich_error(exc, error_code)
            job.error_code = error_code
            job.failed_at = datetime.now(timezone.utc).isoformat()
            self._emit(job, "error", job.percent, job.error)
        except Exception as exc:
            job.duration_s = round(time.monotonic() - _start, 2)
            job.duration_seconds = job.duration_s
            if job.canceled:
                job.cancelled_at = datetime.now(timezone.utc).isoformat()
                self._emit(job, "cancelled", job.percent, "Job canceled by operator")
                return
            job.error = str(exc)
            job.error_code = "UNKNOWN"
            job.failed_at = datetime.now(timezone.utc).isoformat()
            try:
                (job.work_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
            except OSError as write_exc:
                logger.warning("Could not write the error details of job %s: %s", job.id, write_exc)
            self._emit(job, "error", job.percent, str(exc))
        finally:
            with self.lock:
                self._workers.pop(job.id, None)
                if job.canceled and job.stage not in TERMINAL_STAGES:
                    job.stage = "cancelled"
                    job.message = "Job canceled"
                    job.stage_history.append({"stage": "cancelled", "at": datetime.now(timezone.utc).isoformat()})
                    if not job.cancelled_at:
                        job.cancelled_at = datetime.now(timezone.utc).isoformat()
                    self.persist(job)
            self._record(job)
