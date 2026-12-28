from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin
from zipfile import ZipFile

import httpx

logger = logging.getLogger("orchestrator.nodeodm")

ProgressCb = Callable[[str, float, str], None]


def nodeodm_url() -> str:
    return os.environ.get("NODEODM_URL", "http://127.0.0.1:3000").rstrip("/")


def _mime_for(path: Path) -> str:
    s = path.suffix.lower()
    if s == ".txt":
        return "text/plain"
    if s == ".png":
        return "image/png"
    if s in {".tif", ".tiff"}:
        return "image/tiff"
    return "image/jpeg"


@dataclass
class TaskInfo:
    uuid: str
    status_code: int
    progress: float
    message: str
    raw: dict[str, Any]
    gpu_sift_detected: bool = False

    @property
    def completed(self) -> bool:
        return self.status_code == 40

    @property
    def failed(self) -> bool:
        return self.status_code == 30

    @property
    def canceled(self) -> bool:
        return self.status_code == 50


class NodeODMError(RuntimeError):
    pass


class TaskLost(NodeODMError):
    """The engine has nothing left to wait for or download: the task failed, was cancelled, or is unknown."""


def parse_odm_phase(line: str) -> str | None:
    """Extract human-readable photogrammetry stage from raw ODM/NodeODM console line."""
    lower = line.lower()
    if "opensfm" in lower or "structure from motion" in lower:
        return "Sparse Reconstruction (OpenSfM camera alignment)"
    if "extracting features" in lower or "detecting features" in lower:
        return "Feature Extraction (identifying visual keypoints across frames)"
    if "matching" in lower:
        return "Feature Matching (linking keypoints across frames)"
    if "openmvs" in lower or "densify" in lower:
        return "Dense Point Cloud (generating 3D points via OpenMVS)"
    if "meshing" in lower or "reconstructmesh" in lower:
        return "3D Surface Meshing (generating polygon geometry)"
    if "textur" in lower:
        return "Texture Mapping (projecting photo textures onto 3D mesh)"
    if "orthophoto" in lower or "georeferencing" in lower:
        return "Georeferencing & Orthophoto generation"
    if "dem" in lower or "dtm" in lower or "dsm" in lower:
        return "Elevation Model Generation (DEM)"
    return None


class NodeODMClient:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0):
        self.base_url = (base_url or nodeodm_url()).rstrip("/") + "/"
        self.timeout = timeout

    def _url(self, path: str) -> str:
        return urljoin(self.base_url, path.lstrip("/"))

    def info(self) -> dict[str, Any]:
        with httpx.Client(timeout=self.timeout) as client:
            r = client.get(self._url("info"))
            r.raise_for_status()
            return r.json()

    def create_task(
        self,
        images_dir: Path,
        options: list[dict[str, str]],
        zip_path: Path | None = None,
        name: str = "",
        extra_files: list[Path] | None = None,
    ) -> str:
        """
        Upload images to NodeODM. Uses official multi-step lifecycle (/task/new/init ->
        /task/new/upload/{uuid} -> /task/new/commit/{uuid}) with field name 'images',
        falling back to single-shot POST /task/new with multipart field name 'images'.
        Prevents NodeODM 'Unexpected field' multer errors.

        extra_files (e.g. gcp_list.txt) travel in the same 'images' field; NodeODM 3.6.2 moves any
        *.txt other than geo.txt / image_groups.txt to the task's gcp/ folder and passes it as --gcp.
        """
        images = sorted(
            p for p in images_dir.iterdir()
            if p.suffix.lower() in {".jpg", ".jpeg", ".tif", ".tiff", ".png"}
        )
        if not images:
            raise NodeODMError(f"No images in {images_dir}")
        for extra in extra_files or []:
            if not extra.is_file():
                raise NodeODMError(f"Missing upload file: {extra}")
        images = images + list(extra_files or [])

        if zip_path is not None:
            zip_path.parent.mkdir(parents=True, exist_ok=True)
            with ZipFile(zip_path, "w") as zf:
                for image in images:
                    zf.write(image, arcname=image.name)

        with httpx.Client(timeout=120.0) as client:
            # 1. Try official multi-stage init/upload/commit lifecycle
            multi_stage_supported = False
            task_uuid = None
            try:
                # files= forces multipart: NodeODM silently ignores a URL-encoded body here.
                init_fields = {"options": (None, json.dumps(options))}
                if name:
                    init_fields["name"] = (None, name)
                init_res = client.post(self._url("task/new/init"), files=init_fields)
                if init_res.status_code == 200:
                    init_payload = init_res.json()
                    task_uuid = init_payload.get("uuid")
                    if task_uuid:
                        multi_stage_supported = True
                        batch_size = 12
                        for i in range(0, len(images), batch_size):
                            batch = images[i : i + batch_size]
                            files_to_send = []
                            file_handles = []
                            try:
                                for img in batch:
                                    fh = img.open("rb")
                                    file_handles.append(fh)
                                    files_to_send.append(("images", (img.name, fh, _mime_for(img))))
                                upload_res = client.post(
                                    self._url(f"task/new/upload/{task_uuid}"),
                                    files=files_to_send,
                                )
                                if upload_res.status_code >= 400:
                                    self.cancel_task(task_uuid)
                                    raise NodeODMError(
                                        f"NodeODM batch upload rejected for task {task_uuid}: "
                                        f"HTTP {upload_res.status_code} {upload_res.text}"
                                    )
                            finally:
                                for fh in file_handles:
                                    fh.close()

                        commit_res = client.post(self._url(f"task/new/commit/{task_uuid}"))
                        if commit_res.status_code < 400:
                            return str(task_uuid)
                        self.cancel_task(task_uuid)
                        raise NodeODMError(
                            f"NodeODM commit rejected for task {task_uuid}: "
                            f"HTTP {commit_res.status_code} {commit_res.text}"
                        )
                elif init_res.status_code in {404, 405}:
                    logger.info(
                        "NodeODM does not support /task/new/init (status %s); falling back to single-shot upload",
                        init_res.status_code,
                    )
                else:
                    logger.warning(
                        "NodeODM /task/new/init returned status %s (%s); falling back to single-shot upload",
                        init_res.status_code,
                        init_res.text,
                    )
            except NodeODMError:
                raise
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                if multi_stage_supported and task_uuid:
                    self.cancel_task(task_uuid)
                    raise NodeODMError(f"NodeODM connection failed during image upload: {exc}") from exc
                logger.warning("NodeODM multi-stage init connection failed (%s); trying single-shot POST /task/new", exc)
            except Exception as exc:
                if multi_stage_supported and task_uuid:
                    self.cancel_task(task_uuid)
                    raise NodeODMError(f"NodeODM multi-stage upload failed: {exc}") from exc
                logger.warning("NodeODM multi-stage init unexpected error (%s); trying single-shot POST /task/new", exc)

            # 2. Single-shot POST /task/new with field 'images'
            files_to_send = []
            file_handles = []
            try:
                for img in images:
                    fh = img.open("rb")
                    file_handles.append(fh)
                    files_to_send.append(("images", (img.name, fh, _mime_for(img))))

                data_payload: dict[str, str] = {"options": json.dumps(options)}
                if name:
                    data_payload["name"] = name

                r = client.post(
                    self._url("task/new"),
                    data=data_payload,
                    files=files_to_send,
                )
                if r.status_code >= 400:
                    raise NodeODMError(f"NodeODM rejected task: {r.status_code} {r.text}")
                payload = r.json()
                task_uuid = payload.get("uuid")
                if not task_uuid:
                    raise NodeODMError(f"NodeODM did not return a uuid: {payload}")
                return str(task_uuid)
            finally:
                for fh in file_handles:
                    fh.close()

    def task_info(self, uuid: str) -> TaskInfo:
        with httpx.Client(timeout=self.timeout) as client:
            r = client.get(self._url(f"task/{uuid}/info"))
            r.raise_for_status()
            data = r.json()
        if "status" not in data and data.get("error"):  # an unknown task is reported with HTTP 200
            raise TaskLost(f"NodeODM no longer knows task {uuid}: {data['error']}")
        status = data.get("status") or {}
        return TaskInfo(
            uuid=uuid,
            status_code=int(status.get("code", 0)),
            progress=float(data.get("progress") or 0),
            message=str(status.get("errorMessage") or data.get("processingTime") or ""),
            raw=data,
        )

    def task_output(self, uuid: str, line: int = 0) -> list[str]:
        """Fetch incremental console lines from OpenDroneMap."""
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.get(self._url(f"task/{uuid}/output"), params={"line": line})
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list):
                        return [str(item) for item in data if item]
        except Exception as exc:
            logger.debug("Failed to fetch task output for %s line %s: %s", uuid, line, exc)
        return []

    def wait(
        self,
        uuid: str,
        *,
        poll_s: float = 1.5,
        max_silence_s: float = 300.0,
        progress: ProgressCb | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> TaskInfo:
        """Poll until the task ends. The engine may stop answering for max_silence_s before the job is given up."""
        lost_since: float | None = None
        last_line = 0
        last_emitted_pct = -1.0
        last_emitted_msg = ""
        current_phase = "Running photogrammetry pipeline"
        gpu_sift_detected = False

        while True:
            if should_stop and should_stop():
                self.cancel_task(uuid)
                raise NodeODMError("Job canceled")

            try:
                info = self.task_info(uuid)
            except httpx.TransportError as exc:
                lost_since = lost_since or time.monotonic()
                if time.monotonic() - lost_since > max_silence_s:
                    self.cancel_task(uuid)
                    raise NodeODMError(f"NodeODM did not respond for {max_silence_s:.0f} seconds: {exc}") from exc
                if progress:
                    progress("reconstructing", 0.0, "Lost contact with the reconstruction engine; reconnecting")
                time.sleep(poll_s)
                continue
            except httpx.HTTPError as exc:
                raise NodeODMError(f"NodeODM no longer knows task {uuid}: {exc}") from exc
            lost_since = None
            new_lines = self.task_output(uuid, line=last_line)
            if new_lines:
                last_line += len(new_lines)
                for line in new_lines:
                    current_phase = parse_odm_phase(line) or current_phase
                    lower_line = line.lower()
                    if (
                        "using gpu for extracting sift features" in lower_line
                        or "using gpu for image matching" in lower_line
                    ):
                        gpu_sift_detected = True

            if progress:
                pct = round(info.progress, 1)
                if new_lines:
                    # Reconnecting to a long task returns its whole log at once; show only its end.
                    for line in new_lines[-20:] if last_line == len(new_lines) else new_lines:
                        clean_line = line.strip()
                        if clean_line:
                            progress("reconstructing", pct, clean_line)
                            last_emitted_pct = pct
                            last_emitted_msg = clean_line
                else:
                    # Only emit fallback heartbeat if progress percentage increased by >= 1% or message changed
                    fallback_msg = f"{current_phase} ({info.progress:.0f}%)"
                    if abs(pct - last_emitted_pct) >= 1.0 or fallback_msg != last_emitted_msg:
                        progress("reconstructing", pct, fallback_msg)
                        last_emitted_pct = pct
                        last_emitted_msg = fallback_msg

            if info.completed:
                info.gpu_sift_detected = gpu_sift_detected
                return info
            if info.failed or info.canceled:
                raise TaskLost(info.message or f"NodeODM task {uuid} failed ({info.status_code})")
            time.sleep(poll_s)

    def cancel_task(self, uuid: str) -> bool:
        """Cancel task using POST /task/cancel or POST /task/{uuid}/cancel."""
        cancelled = False
        try:
            with httpx.Client(timeout=self.timeout) as client:
                r = client.post(self._url("task/cancel"), data={"uuid": uuid})
                if r.status_code == 200:
                    cancelled = True
                else:
                    r2 = client.post(self._url(f"task/{uuid}/cancel"))
                    if r2.status_code == 200:
                        cancelled = True
        except Exception as exc:
            logger.warning("Error sending cancel to NodeODM for task %s: %s", uuid, exc)
        return cancelled

    def ping(self) -> dict[str, Any]:
        return self.info()

    def download_asset(self, uuid: str, asset: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the final name and renamed only when complete, so a cut transfer never looks like a finished file.
        part = dest.with_name(dest.name + ".part")
        try:
            with httpx.Client(timeout=None) as client:
                with client.stream("GET", self._url(f"task/{uuid}/download/{asset}")) as r:
                    r.raise_for_status()
                    with part.open("wb") as fh:
                        for chunk in r.iter_bytes():
                            fh.write(chunk)
            os.replace(part, dest)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return dest


def cli_main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Submit a folder of stills to NodeODM")
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--url", default=None)
    parser.add_argument("--preset", default="medium", choices=["low", "medium", "high"])
    args = parser.parse_args(argv)

    from orchestrator.presets import preset_options

    client = NodeODMClient(args.url)
    zip_path = args.out / "upload.zip"
    uuid = client.create_task(args.images, preset_options(args.preset), zip_path)
    print(f"task {uuid}", flush=True)
    client.wait(uuid, progress=lambda s, p, m: print(f"[{s}] {p:.0f}% {m}", flush=True))
    client.download_asset(uuid, "all.zip", args.out / "all.zip")
    print(f"downloaded {args.out / 'all.zip'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(cli_main())
