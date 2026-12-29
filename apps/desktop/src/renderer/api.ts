import { useEffect, useState } from "react";
import type { ModelTransform } from "./utils/coords";

export type Job = {
  id: string;
  name: string;
  description: string;
  stage: string;
  percent: number;
  message: string;
  error: string | null;
  errorCode?: string | null;
  geotagged: number;
  frameCount: number;
  preset: string;
  hasModel: boolean;
  isGeoreferenced?: boolean;
  georeferencing?: {
    odmGeoreferencingOutputAvailable?: boolean;
    gpuSiftUsed?: boolean;
    modelTransform?: ModelTransform | null;
    [key: string]: any;
  };
  captureStart?: string | null;
  captureEnd?: string | null;
  accuracy?: Record<string, any>;
  provenance?: Record<string, any>;
  pauseForGcp?: boolean;
  /** Opt-in workflow for surveyed points: the control points, and under `check` the checkpoints the engine never got. */
  gcp?: Record<string, any>;
  /** Id of the project this one repeats. */
  reproduces?: string | null;
  heightRetryAvailable?: boolean; // the camera heights warned; a retry with GPS accuracy 1 can be started
  /** Finished step a stopped project can continue from; null when it can only start again from the video. */
  resumeFrom?: "queue" | "frames" | "engine" | "archive" | null;
  createdAt: string;
  updatedAt?: string;
  startedAt?: string | null;
  completedAt?: string | null;
  failedAt?: string | null;
  cancelledAt?: string | null;
  durationSeconds?: number;
  videoPath: string;
  srtPath?: string | null;
  fps?: number;
  blurThreshold?: number;
  extract?: {
    rawFrames?: number;
    retainedFrames?: number;
    droppedBlur?: number;
    droppedDuplicates?: number;
    geotaggedFrames?: number;
    masksGenerated?: number;
    duration?: number | null;
    fps?: number | null;
    resolution?: string | null;
  };
  assets?: { glb?: boolean; laz?: boolean; orthophoto?: boolean; dsm?: boolean; dtm?: boolean; report?: boolean };
};

export type ServiceState = {
  ok: boolean;
  status: string; // "running" | "stopped" | "connected" | "unreachable" | "unavailable" | "detected" | "missing" | "not_installed" | "error"
  message?: string;
  recovery?: string;
  version?: string;
  url?: string;
  path?: string | null;
  info?: Record<string, any>;
};

export type SystemStatus = {
  cpuPercent: number;
  ramUsedGb: number;
  ramTotalGb: number;
  ramPercent: number;
  diskUsedGb: number;
  diskFreeGb?: number;
  diskTotalGb: number;
  docker: ServiceState;
  nodeodm: ServiceState;
  ffmpeg?: ServiceState & { detected?: boolean };
  masksAvailable?: boolean;
  gpuAvailable?: boolean;
  gpuName?: string | null;
  nvidiaSmiAvailable?: boolean;
  cudaAvailable?: boolean;
  nodeodmAcceleration?: string;
  gpuUtilization?: number | null;
  gpuMemoryUsed?: number | null;
  gpuMemoryTotal?: number | null;
  gpuTemperature?: number | null;
};

export type HealthStatus = {
  ok: boolean;
  message: string;
  docker?: ServiceState;
  nodeodm?: ServiceState;
  ffmpeg?: ServiceState & { detected?: boolean };
  gpu?: {
    available?: boolean;
    name?: string | null;
    nvidiaSmi?: boolean;
    cuda?: boolean;
    acceleration?: string;
    message?: string;
  };
};

/** Formats an ISO 8601 UTC timestamp string into local HH:MM:SS in user's timezone */
export function formatLocalTime(isoStr: string | null | undefined): string {
  if (!isoStr) return "--:--:--";
  try {
    const d = new Date(isoStr);
    if (isNaN(d.getTime())) {
      return isoStr.length >= 19 ? isoStr.slice(11, 19) : isoStr;
    }
    return d.toLocaleTimeString(undefined, {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
  } catch {
    return String(isoStr);
  }
}

/** Local date and time, with the year only when it is not this year. */
export function formatDateTime(isoStr: string | null | undefined): string {
  const d = new Date(isoStr ?? "");
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
    year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric",
  });
}

/** Setup state pushed by the Electron main process; progress is null unless the percentage is known. */
export type EngineStatus = { phase: string; message: string; progress?: number | null };

declare global {
  interface Window {
    dt?: {
      // File dialogs
      pickVideo:    () => Promise<string | null>;
      pickSrt:      () => Promise<string | null>;
      pickGcp?:     () => Promise<string | null>;
      openJobFrames?: (jobId: string) => Promise<{ ok: boolean; error?: string }>;
      // Environment
      env:          () => Promise<{ apiBase: string; apiToken?: string; isPackaged: boolean; version?: string }>;
      envSync:      () => { apiBase: string; apiToken?: string; isPackaged: boolean; version?: string } | null;
      saveAsset?:   (opts: { jobId: string; asset: string; defaultFilename?: string }) => Promise<{ ok: boolean; path?: string; canceled?: boolean; error?: string }>;
      pathForFile:  (file: File) => string;
      grantImports?: (paths: string[]) => Promise<{ ok: boolean; error?: string }>;
      readLicence?: (name: string) => Promise<{ ok: true; text: string } | { ok: false; error: string }>;
      // Shell
      openExternal: (url: string) => Promise<void>;
      // Backend control
      getLogs:      () => Promise<Array<{ ts: string; level: string; message: string }>>;
      getStatus:    () => Promise<EngineStatus>;
      retryEngineSetup?: () => Promise<{ ok: boolean; error?: string }>;
      cancelEngineSetup?: () => Promise<{ ok: boolean; error?: string }>;
      getPrefs?:    () => Promise<{ gpu: boolean }>;
      setPrefs?:    (partial: { gpu?: boolean }) => Promise<{ gpu: boolean }>;
      // Events (returns unsubscribe fn)
      onAppLog:     (callback: (entry: { ts: string; level: string; message: string }) => void) => () => void;
      onAppStatus?: (callback: (status: EngineStatus) => void) => () => void;
    };
  }
}

/** Custom API error with HTTP status code */
export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

/** Readable text for any failure: the API reports `{"detail": …}`, which must not reach the user as JSON. */
export function errorText(err: unknown): string {
  const text = err instanceof Error ? err.message : String(err);
  try {
    const { detail, error } = JSON.parse(text);
    if (typeof (detail ?? error) === "string") return detail ?? error;
  } catch { /* already plain text */ }
  return text;
}

const initialEnv = typeof window !== "undefined" && window.dt?.envSync ? window.dt.envSync() : null;
let cachedBase = initialEnv?.apiBase || "http://127.0.0.1:8765";
let cachedToken = initialEnv?.apiToken || "";

export async function apiBase(): Promise<string> {
  if (window.dt?.env) {
    const env = await window.dt.env();
    cachedBase = env.apiBase;
    if (env.apiToken) {
      cachedToken = env.apiToken;
    }
  }
  return cachedBase;
}

export function apiBaseSync(): string {
  if (!cachedToken && typeof window !== "undefined" && window.dt?.envSync) {
    const s = window.dt.envSync();
    if (s?.apiBase) cachedBase = s.apiBase;
    if (s?.apiToken) cachedToken = s.apiToken;
  }
  return cachedBase;
}

export function apiTokenSync(): string {
  if (!cachedToken && typeof window !== "undefined" && window.dt?.envSync) {
    const s = window.dt.envSync();
    if (s?.apiToken) cachedToken = s.apiToken;
  }
  return cachedToken;
}

/** Wraps a fetch promise with a 30-second timeout */
function withTimeout<T>(promise: Promise<T>, ms = 30_000): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => {
      reject(new ApiError(0, "The processing service took too long to answer."));
    }, ms);
    promise.then(
      (v) => { clearTimeout(timer); resolve(v); },
      (e) => { clearTimeout(timer); reject(e); },
    );
  });
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  await waitForBackendStart();
  const base = await apiBase();
  const token = apiTokenSync();
  const headers = new Headers(init?.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  let res: Response;
  try {
    res = await withTimeout(fetch(`${base}${path}`, { ...init, headers }));
  } catch (err) {
    if (err instanceof ApiError) throw err;
    throw new ApiError(0, "The processing service is not answering.");
  }
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new ApiError(res.status, text || res.statusText);
  }
  return res.json() as Promise<T>;
}

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  await waitForBackendStart();
  const base = await apiBase();
  const token = apiTokenSync();
  const headers = new Headers(init?.headers);
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return withTimeout(fetch(`${base}${path}`, { ...init, headers }));
}

/**
 * Resolves once Electron has started the orchestrator or given up on it. The window opens before the backend listens,
 * so a check sent sooner is refused and logged as a connection error.
 */
let backendStarted = false;
async function waitForBackendStart(timeoutMs = 60_000): Promise<void> {
  const dt = typeof window !== "undefined" ? window.dt : undefined;
  if (backendStarted || !dt?.getStatus) return;
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const status = await dt.getStatus().catch(() => null);
    if (!status || (status.phase !== "starting" && status.phase !== "api")) {
      backendStarted = true;
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
}

/** Poll /health every `intervalMs` ms and return connectivity status */
export function useHealth(intervalMs = 10_000): HealthStatus {
  const [status, setStatus] = useState<HealthStatus>({ ok: false, message: "Connecting…" });

  useEffect(() => {
    let mounted = true;
    async function check() {
      await waitForBackendStart();
      if (!mounted) return;
      try {
        const data = await fetchJson<{
          ok: boolean;
          docker?: ServiceState;
          nodeodm?: ServiceState;
          ffmpeg?: ServiceState & { detected?: boolean };
          gpu?: any;
        }>("/health");
        if (!mounted) return;
        setStatus({
          ok: data.ok ?? true,
          message: data.ok ? "Backend connected" : "Backend degraded",
          docker: data.docker,
          nodeodm: data.nodeodm,
          ffmpeg: data.ffmpeg,
          gpu: data.gpu,
        });
      } catch (err) {
        if (!mounted) return;
        const msg = err instanceof ApiError ? err.message : "Backend not available.";
        setStatus({
          ok: false,
          message: msg,
          docker: { ok: false, status: "unavailable", message: "Backend offline" },
          nodeodm: { ok: false, status: "unavailable", message: "Backend offline" },
          ffmpeg: { ok: false, status: "unavailable", message: "Backend offline" },
        });
      }
    }
    void check();
    const id = setInterval(() => void check(), intervalMs);
    return () => { mounted = false; clearInterval(id); };
  }, [intervalMs]);

  return status;
}

/**
 * Downloads an asset from orchestrator securely using Authorization: Bearer header.
 * Uses native Electron save dialog with streaming destination if in Electron;
 * falls back to authenticated fetch + blob download in browser.
 * Resolves to false only when the user cancels; a failed export throws.
 */
export async function downloadAsset(jobId: string, asset: string, defaultFilename?: string): Promise<boolean> {
  const filename = defaultFilename || asset;
  if (typeof window !== "undefined" && window.dt?.saveAsset) {
    const res = await window.dt.saveAsset({ jobId, asset, defaultFilename: filename });
    if (!res.ok && !res.canceled) throw new Error(res.error || "The file could not be saved");
    return res.ok;
  }

  // Browser fallback using authenticated fetch + blob
  const res = await apiFetch(`/jobs/${encodeURIComponent(jobId)}/assets/${encodeURIComponent(asset)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${res.statusText}`);
  const blobUrl = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
  return true;
}

export function formatDuration(seconds: number | undefined | null): string {
  if (seconds === undefined || seconds === null || isNaN(seconds) || seconds < 0) return "—";
  if (seconds < 1) return "< 1s";
  // Round the whole duration first, so 299.6 s reads as 5m 0s rather than 4m 60s.
  const total = Math.round(seconds);
  if (total < 60) return `${total}s`;
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m < 60) return `${m}m ${s}s`;
  const h = Math.floor(m / 60);
  const remM = m % 60;
  return `${h}h ${remM}m ${s}s`;
}
