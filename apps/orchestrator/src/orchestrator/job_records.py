from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import uuid
from pathlib import Path
from typing import Any

from pipeline.extract import ExtractConfig

from orchestrator.job_model import TERMINAL_STAGES, Job
from orchestrator.job_outputs import point_cloud_file
from orchestrator.presets import canonical_preset, detect_preset

logger = logging.getLogger("orchestrator.jobs")


class JobRecords:
    def is_worker_running(self, job_id: str) -> bool:
        with self.lock:
            worker = self._workers.get(job_id)
            return bool(worker and worker.is_alive())

    def create(
        self,
        video_path: Path,
        srt_path: Path | None = None,
        preset: str | None = None,
        generate_masks: bool = False,
        loop: asyncio.AbstractEventLoop | None = None,
        *,
        name: str = "",
        description: str = "",
        fps: float = 3.0,
        blur_threshold: float = 40.0,
        capture_start: str | None = None,
        capture_end: str | None = None,
        pause_for_gcp: bool = False,
        reproduces: dict[str, Any] | None = None,
        capture_check: dict[str, Any] | None = None,
        gps_accuracy: float | None = None,
        height_retry_of: str | None = None,
    ) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(
            id=job_id,
            video_path=video_path,
            srt_path=srt_path,
            preset=canonical_preset(preset or detect_preset()),
            generate_masks=generate_masks,
            work_dir=self.root / job_id,
            name=name or video_path.stem,
            description=description,
            loop=loop,
            fps=fps,
            blur_threshold=blur_threshold,
            capture_start=capture_start,
            capture_end=capture_end,
            pause_for_gcp=pause_for_gcp,
            reproduces=reproduces or {},
            gps_accuracy=gps_accuracy,
            height_retry_of=height_retry_of,
        )
        job.work_dir.mkdir(parents=True, exist_ok=True)
        with self.lock:
            self.jobs[job_id] = job
        job.stage_history.append({"stage": "queued", "at": job.created_at})
        self._emit(job, "queued", 0, "Queued")
        self._record(job, recordedBy="run", settings=self._settings(job), software=self._software(),
                     **({"captureCheck": capture_check} if capture_check else {}))
        return job

    @staticmethod
    def _extract_config(job: Job) -> ExtractConfig:
        return ExtractConfig(
            video_path=job.video_path,
            output_dir=job.work_dir / "extract",
            srt_path=job.srt_path,
            generate_masks=job.generate_masks,
            fps=job.fps,
            blur_threshold=job.blur_threshold,
        )

    def _settings(self, job: Job) -> dict[str, Any]:
        config = self._extract_config(job)
        return {
            "preset": job.preset, "fps": config.fps, "blurThreshold": config.blur_threshold, "masks": config.generate_masks,
            "minMovement": config.min_movement, "minRetainedFrames": config.min_retained_frames, "jpegQuality": config.jpeg_quality,
            "pauseForGcp": job.pause_for_gcp,
            **({"gpsAccuracy": job.gps_accuracy} if job.gps_accuracy is not None else {}),
        }

    def _manifest_of_older_project(self, job: Job) -> dict[str, Any]:
        """Only what job.json holds. Hashing the inputs now would not prove they are the files used then."""
        unknown = {"bytes": None, "sha256": None}
        return {
            "recordedBy": "earlier version",
            "inputs": {
                "video": {"fileName": job.video_path.name, **unknown},
                "telemetry": {"fileName": job.srt_path.name, **unknown} if job.srt_path else None,
            },
            "settings": {**self._settings(job), "minMovement": None, "minRetainedFrames": None, "jpegQuality": None},
            "software": {"poseye": None},
        }

    def _record(self, job: Job, **sections: Any) -> None:
        """save_manifest for a running job: a manifest problem must not cost the user hours of processing."""
        try:
            self.save_manifest(job, **sections)
        except Exception as exc:
            logger.error("Could not update the manifest of job %s: %s", job.id, exc)

    def get(self, job_id: str) -> Job | None:
        with self.lock:
            return self.jobs.get(job_id)

    def list(self) -> list[Job]:
        with self.lock:
            return sorted(self.jobs.values(), key=lambda j: j.created_at, reverse=True)

    def delete(self, job: Job) -> bool:
        """Remove a finished project. True when the engine is still stopping its task (it will be retried)."""
        with self._deletion_lock:
            if job.stage not in TERMINAL_STAGES or self.is_worker_running(job.id):
                raise RuntimeError(
                    f"Cannot delete active job '{job.id}' in stage '{job.stage}'. Cancel it first and wait for worker termination."
                )

            with self.lock:
                self.jobs.pop(job.id, None)

            engine_stopping = False
            if job.nodeodm_uuid and job.stage != "ready":
                # Otherwise the engine keeps computing for it, and the next project waits behind that.
                # Recorded first, so a cancel that fails (engine offline) is retried after the folder is gone.
                self._remember_cancel(job.nodeodm_url, job.nodeodm_uuid)
                engine_stopping = not self._try_cancel(job.nodeodm_url, job.nodeodm_uuid)
                if engine_stopping:
                    self._start_cancel_retry()

            # Safe cleanup of workspace
            shutil.rmtree(job.work_dir, ignore_errors=True)
            return engine_stopping

    def persist(self, job: Job) -> None:
        """Atomic metadata persistence protecting against incomplete writes."""
        odm_dir = job.work_dir / "odm"
        payload = {
            "id": job.id,
            "name": job.name,
            "description": job.description,
            "videoPath": str(job.video_path),
            "srtPath": str(job.srt_path) if job.srt_path else None,
            "preset": job.preset,
            "generateMasks": job.generate_masks,
            "stage": job.stage,
            "percent": job.percent,
            "message": job.message,
            "error": job.error,
            "errorCode": job.error_code,
            "geotagged": job.geotagged,
            "frameCount": job.frame_count,
            "isGeoreferenced": job.is_georeferenced,
            "georeferencing": job.georeferencing,
            "modelStats": job.model_stats,
            "captureStart": job.capture_start,
            "captureEnd": job.capture_end,
            "accuracy": job.accuracy,
            "provenance": job.provenance,
            "pauseForGcp": job.pause_for_gcp,
            "gcp": job.gcp,
            "reproduces": job.reproduces,
            **({"gpsAccuracy": job.gps_accuracy} if job.gps_accuracy is not None else {}),
            **({"heightRetryOf": job.height_retry_of} if job.height_retry_of else {}),
            "checkpoint": job.checkpoint,
            "resumes": job.resumes,
            "stageHistory": job.stage_history,
            "nodeodmUuid": job.nodeodm_uuid,
            "nodeodmUrl": job.nodeodm_url,
            "createdAt": job.created_at,
            "updatedAt": job.updated_at,
            "extract": job.extract_stats,
            "fps": job.fps,
            "blurThreshold": job.blur_threshold,
            "durationS": job.duration_s,
            "durationSeconds": job.duration_seconds,
            "startedAt": job.started_at,
            "completedAt": job.completed_at,
            "failedAt": job.failed_at,
            "cancelledAt": job.cancelled_at,
            "hasModel": bool(job.glb_path and job.glb_path.is_file()),
            "assets": {
                "glb": (job.work_dir / "model.glb").is_file(),
                "laz": point_cloud_file(odm_dir) is not None,
                "orthophoto": odm_dir.exists() and any(odm_dir.rglob("*orthophoto*.tif")),
                "dsm": odm_dir.exists() and any(odm_dir.rglob("*dsm*.tif")),
                "dtm": odm_dir.exists() and any(odm_dir.rglob("*dtm*.tif")),
                "report": odm_dir.exists() and any(odm_dir.rglob("*report*.pdf")),
            },
        }

        tmp_file = job.work_dir / "job.json.tmp"
        final_file = job.work_dir / "job.json"
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_file, final_file)
        except Exception as exc:
            logger.error("Failed to persist job %s metadata: %s", job.id, exc)
