from __future__ import annotations




import collections


import os

import secrets

import shutil

import sys


import threading
import time

from contextlib import asynccontextmanager

from datetime import datetime, timezone

from pathlib import Path




import psutil
from fastapi import Depends, FastAPI, HTTPException, Request

from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import JSONResponse

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer




from orchestrator import annotations
from orchestrator import history
from orchestrator import projects_lock

from orchestrator.jobs import JobStore

from orchestrator.manifest import ManifestError

from orchestrator.presets import detect_preset

from orchestrator.system import jobs_root, system_status



ORCHESTRATOR_VERSION = "1.1.0-beta.1"



JOBS_ROOT = jobs_root()

MIN_FREE_BYTES = 5 * 1024**3  # frames, the engine archive and its unpacked copy all land on this drive
MIN_AVAILABLE_RAM_BYTES = 2 * 1024**3  # below this the engine swaps to disk and runs for days; refuse before queueing

# One writer per projects folder: taken before the store reconciles it, so a second copy of the app,
# or posEye-cli on the same folder, fails with a message instead of corrupting project records.
try:
    _PROJECTS_LOCK = projects_lock.acquire(JOBS_ROOT, f"posEye app {ORCHESTRATOR_VERSION}", wait_s=5.0)
except projects_lock.ProjectsFolderBusy as exc:
    # The desktop app shows this line from the backend's output: say what holds the folder and what to close.
    print(f"posEye cannot start: {exc}", file=sys.stderr, flush=True)
    raise SystemExit(5)
store = JobStore(JOBS_ROOT, ORCHESTRATOR_VERSION)



_STATUS_CACHE: dict | None = None

_STATUS_CHECKED = 0.0

_STATUS_LOCK = threading.Lock()

_STATUS_REFRESH = threading.Lock()



# Per-launch API token for local API security (empty string disables auth in dev/tests if env not set)

API_TOKEN = os.environ.get("DT_API_TOKEN", "")
GRANT_TOKEN = os.environ.get("DT_GRANT_TOKEN", "")



# ---------------------------------------------------------------------------

# In-memory circular buffer for orchestrator-level log entries

# ---------------------------------------------------------------------------

_APP_LOG: collections.deque[dict] = collections.deque(maxlen=500)





def _app_log(level: str, message: str) -> None:

    _APP_LOG.append(

        {

            "ts": datetime.now(timezone.utc).isoformat(),

            "level": level,

            "message": message,

        }

    )

    print(message, flush=True)





@asynccontextmanager

async def lifespan(app: FastAPI):

    # Startup diagnostics

    try:

        import fastapi as _fastapi

        import trimesh as _trimesh

        import httpx as _httpx



        fa_ver = getattr(_fastapi, "__version__", "?")

        tm_ver = getattr(_trimesh, "__version__", "?")

        hx_ver = getattr(_httpx, "__version__", "?")

    except Exception:

        fa_ver = tm_ver = hx_ver = "?"



    py_ver = sys.version.split()[0]

    _app_log(

        "INFO",

        f"posEye orchestrator v{ORCHESTRATOR_VERSION} started — Python {py_ver} | "

        f"fastapi={fa_ver} trimesh={tm_ver} httpx={hx_ver}",

    )

    threading.Thread(target=_refresh_status_cache, name="poseye-status", daemon=True).start()

    yield





app = FastAPI(title="posEye Orchestrator", version=ORCHESTRATOR_VERSION, lifespan=lifespan)



# Allowed CORS origins: restricted strictly to desktop Electron origins and local development hosts

DEFAULT_ALLOWED_ORIGINS = [

    "poseye://app",

    "http://127.0.0.1:5173",

    "http://localhost:5173",

]

_env_origins = os.environ.get("DT_ALLOWED_ORIGINS")

allowed_origins = list(DEFAULT_ALLOWED_ORIGINS)

if _env_origins:

    for _o in _env_origins.split(","):

        _o = _o.strip()

        if _o and _o not in allowed_origins:

            allowed_origins.append(_o)



app.add_middleware(

    CORSMiddleware,

    allow_origins=allowed_origins,

    allow_credentials=False,

    allow_methods=["GET", "POST", "DELETE", "OPTIONS", "HEAD"],

    allow_headers=["*"],

)





# Token authentication dependency

bearer_scheme = HTTPBearer(auto_error=False)





def verify_api_token(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> None:

    if not API_TOKEN:

        return

    token = None

    if creds:

        token = creds.credentials

    if not token:

        token = request.headers.get("x-api-token")

    if not secrets.compare_digest((token or "").encode(), API_TOKEN.encode()):

        raise HTTPException(status_code=401, detail="Unauthorized: invalid or missing API token")





from orchestrator.import_paths import REGISTRY, ImportNotAllowed


def _known_import_paths() -> list[Path]:

    known: list[Path] = []

    for job in store.jobs.values():

        for attr in ("video_path", "srt_path"):

            value = getattr(job, attr, None)

            if value:

                known.append(Path(value))

    return known


def _import(raw: str | None) -> Path:

    try:

        return REGISTRY.check(raw, _known_import_paths())

    except ImportNotAllowed as exc:

        raise HTTPException(403, str(exc)) from exc





@app.exception_handler(Exception)

async def unhandled(_: Request, exc: Exception) -> JSONResponse:

    if isinstance(exc, HTTPException):

        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    return JSONResponse(status_code=500, content={"error": str(exc), "stage": "unknown"})





# ---------------------------------------------------------------------------

# Health endpoint (service identity & version contract)

# ---------------------------------------------------------------------------

def _checking_status() -> dict:

    pending = {"ok": False, "status": "checking", "message": "Checking…", "version": "", "recovery": ""}

    return {

        "docker": dict(pending),

        "nodeodm": {**pending, "url": ""},

        "ffmpeg": {**pending, "detected": False, "path": None},

        "gpuAvailable": False,

        "gpuName": None,

        "nvidiaSmiAvailable": False,

        "cudaAvailable": False,

        "nodeodmAcceleration": "checking",

        "message": "Checking hardware…",

    }





def _refresh_status_cache() -> None:

    if not _STATUS_REFRESH.acquire(blocking=False):

        return  # a check is already running; each one starts several processes

    try:

        _refresh_status()

    finally:

        _STATUS_REFRESH.release()


def _refresh_status() -> None:

    global _STATUS_CACHE, _STATUS_CHECKED

    before = _STATUS_CACHE or {}

    def changed(service: str) -> bool:

        return before.get(service, {}).get("ok") != data.get(service, {}).get("ok")

    try:

        data = system_status()

    except Exception as exc:

        _app_log("ERROR", f"[posEye] system_status() check failed: {exc}")

        data = _checking_status()

        data["docker"]["status"] = "error"

        data["docker"]["message"] = str(exc)

    else:

        ffmpeg = data.get("ffmpeg", {})

        if not changed("ffmpeg"):

            pass

        elif ffmpeg.get("ok"):

            _app_log("INFO", f"[posEye] ffmpeg: detected at {ffmpeg.get('path')}")

        else:

            _app_log("WARNING", f"[posEye] ffmpeg: NOT detected — {ffmpeg.get('error', 'not found')}")

        docker = data.get("docker", {})

        if not changed("docker"):

            pass

        elif docker.get("ok"):

            _app_log("INFO", f"[posEye] Docker: Running {docker.get('version', '')}")

        else:

            _app_log("WARNING", "[posEye] Docker: not available or not running")

        nodeodm = data.get("nodeodm", {})

        if not changed("nodeodm"):

            pass

        elif nodeodm.get("ok"):

            _app_log("INFO", f"[posEye] NodeODM: Connected at {nodeodm.get('url')}")

        else:

            _app_log("WARNING", f"[posEye] NodeODM: not reachable at {nodeodm.get('url')} — is Docker running?")

    with _STATUS_LOCK:

        _STATUS_CACHE = data

        _STATUS_CHECKED = time.monotonic()





def _status_snapshot() -> dict:

    with _STATUS_LOCK:

        if _STATUS_CACHE is not None:

            return _STATUS_CACHE

    return _checking_status()





@app.get("/health")

def health() -> dict:

    status = _status_snapshot()

    # The app polls only this endpoint, so it has to notice an engine that starts or stops later.
    if time.monotonic() - _STATUS_CHECKED > (30 if status.get("nodeodm", {}).get("ok") else 4):

        threading.Thread(target=_refresh_status_cache, name="poseye-status", daemon=True).start()

    not_running = {"ready", "error", "cancelled", "interrupted", "awaiting_gcp"}

    active_jobs = sum(1 for j in store.jobs.values() if j.stage not in not_running)

    return {

        "serviceId": "poseye-orchestrator",

        "product": "posEye",

        "component": "Orchestrator",

        "orchestratorVersion": ORCHESTRATOR_VERSION,

        "ok": True,

        "defaultPreset": detect_preset(),

        "ffmpeg": status.get("ffmpeg"),

        "nodeodm": status.get("nodeodm"),

        "docker": status.get("docker"),

        "gpu": {

            "available": status.get("gpuAvailable", False),

            "name": status.get("gpuName"),

            "nvidiaSmi": status.get("nvidiaSmiAvailable", False),

            "cuda": status.get("cudaAvailable", False),

            "acceleration": status.get("nodeodmAcceleration"),

            "message": status.get("message"),

        },

        "pythonVersion": sys.version.split()[0],

        "activeJobs": active_jobs,

    }





def _store_status(data: dict) -> None:

    global _STATUS_CACHE

    with _STATUS_LOCK:

        _STATUS_CACHE = data


def _manifest(job) -> dict:
    try:
        return store.save_manifest(job)
    except ManifestError as exc:
        raise HTTPException(409, str(exc)) from exc


def _require_free_space() -> None:
    free = shutil.disk_usage(JOBS_ROOT).free
    if free < MIN_FREE_BYTES:
        raise HTTPException(507, f"Only {free / 1e9:.1f} GB is free on the projects drive. Free at least {MIN_FREE_BYTES / 1e9:.0f} GB and try again.")
    # A check of what is free right now: other programs may take memory, so a project may still fail later.
    available = psutil.virtual_memory().available
    if available < MIN_AVAILABLE_RAM_BYTES:
        raise HTTPException(507, f"Only {available / 1e9:.1f} GB of memory is free. Close other programs, free at least {MIN_AVAILABLE_RAM_BYTES / 1e9:.0f} GB and try again.")


@app.exception_handler(annotations.AnnotationError)
def _drawing_without_meaning(_request: Request, exc: annotations.AnnotationError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(history.HistoryError)
def _pair_not_comparable(_request: Request, exc: history.HistoryError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409)


@app.exception_handler(annotations.AnnotationsUnusable)
def _drawings_unusable(_request: Request, exc: annotations.AnnotationsUnusable) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 409)


def _statuses_of(job_id: str) -> dict[str, str]:
    """Each measurement kind's eligibility status for a finished project. See orchestrator/eligibility.py."""
    return _quality(_map_job(job_id))["measurementEligibility"]["measurements"]





LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def check_startup_auth(token: str, host: str, allow_unauthenticated: bool) -> None:
    """Refuse to start an API that anyone on the machine could call.

    The desktop app always sets DT_API_TOKEN. Running the orchestrator on its own
    needs a token too. The only way to run without one is an explicit
    DT_ALLOW_UNAUTHENTICATED=1, and that is refused for any non-loopback host.
    """
    if token:
        return
    if not allow_unauthenticated:
        raise SystemExit(
            "DT_API_TOKEN is not set, so the local API would accept requests without a token. "
            "Set DT_API_TOKEN, or set DT_ALLOW_UNAUTHENTICATED=1 for local development only."
        )
    if host not in LOOPBACK_HOSTS:
        raise SystemExit(
            f"DT_ALLOW_UNAUTHENTICATED=1 is only allowed with a loopback DT_HOST, not {host!r}."
        )


def run() -> None:

    import uvicorn

    host = os.environ.get("DT_HOST", "127.0.0.1")
    check_startup_auth(
        API_TOKEN,
        host,
        os.environ.get("DT_ALLOW_UNAUTHENTICATED", "") == "1",
    )

    port = int(os.environ.get("DT_PORT", "8765"))

    uvicorn.run(app, host=host, port=port, reload=False)





# Route groups are imported after the shared state above exists; they read it through this module at call time.
from orchestrator import api_system  # noqa: E402
from orchestrator import api_jobs  # noqa: E402
from orchestrator import api_gcp  # noqa: E402
from orchestrator import api_assets  # noqa: E402
from orchestrator import api_map  # noqa: E402
from orchestrator import api_replay  # noqa: E402
from orchestrator import api_compare  # noqa: E402
from orchestrator import api_logs  # noqa: E402
from orchestrator import api_events  # noqa: E402
from orchestrator.api_jobs import _quality  # noqa: E402
from orchestrator.api_map import _map_job  # noqa: E402
# Re-exported for tests that read these names from orchestrator.main.
from orchestrator.api_models import _out  # noqa: E402,F401
# Tests patch height_agreement on orchestrator.main; the job routes read it through that module.
from orchestrator.cameras import height_agreement  # noqa: E402,F401
app.include_router(api_system.router)
app.include_router(api_jobs.router)
app.include_router(api_gcp.router)
app.include_router(api_assets.router)
app.include_router(api_map.router)
app.include_router(api_replay.router)
app.include_router(api_compare.router)
app.include_router(api_logs.router)
app.include_router(api_events.router)


if __name__ == "__main__":

    run()

