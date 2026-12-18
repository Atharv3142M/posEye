import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, fetchJson, formatLocalTime } from "../api";
import Button from "../components/Button";
import Card from "../components/Card";
import GcpTagger from "../components/GcpTagger";
import { ExportSession, type ExportResult } from "../utils/gcpTagger";
import ProgressBar from "../components/ProgressBar";
import { useProject } from "../hooks/useProject";
import { useJobEvents } from "../hooks/useWebSocket";

const PIPELINE = [
  { id: "queued", label: "Input validation & queuing", desc: "Verifying input files" },
  { id: "validating", label: "Video integrity check", desc: "Checking codec, container & streams" },
  { id: "extracting", label: "Frame extraction", desc: "Decoding video into high-resolution frames" },
  { id: "filtering", label: "Quality & blur filtering", desc: "Removing motion-blurred and duplicate frames" },
  { id: "geotagging", label: "SRT & GPS geotagging", desc: "Interpolating camera telemetry into EXIF" },
  { id: "masking", label: "Dynamic masking", desc: "Optional AI masking of moving objects" },
  { id: "awaiting_gcp", label: "Ground control points", desc: "Paused for your gcp_list.txt", gcpOnly: true },
  { id: "uploading", label: "NodeODM task initialization", desc: "Packaging dataset and initializing task" },
  { id: "reconstructing", label: "Photogrammetry reconstruction", desc: "SfM, Dense Point Cloud, Mesh & Texture" },
  { id: "postprocessing", label: "Output processing", desc: "Extracting OBJ, LAZ and GeoTIFF assets" },
  { id: "converting", label: "GLB 3D conversion", desc: "Optimizing 3D mesh for web/desktop viewer" },
  { id: "ready", label: "3D model ready", desc: "Reconstruction complete and interactive" },
];

function stageIndex(order: string[], stage: string): number {
  if (stage === "error" || stage === "cancelled") return -1;
  const i = order.indexOf(stage);
  return i >= 0 ? i : 0;
}

type StagedFrames = { framesDir: string; frames: Array<{ name: string; width: number; height: number }> };

/** Opt-in GCP pause: show the staged frames, take an externally prepared gcp_list.txt, report validation. */
function GcpPanel({ jobId, onSubmitted }: { jobId: string; onSubmitted: () => void }) {
  const [staged, setStaged] = useState<StagedFrames | null>(null);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [tagging, setTagging] = useState(false);
  const [, rerender] = useState(0);
  // Owns the selected GCP file, so a tagger export can never replace a file the operator chose.
  const [session] = useState(() => new ExportSession(
    (body) => fetchJson<ExportResult>(`/jobs/${jobId}/gcp/export`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    () => rerender((n) => n + 1),
  ));
  const gcpPath = session.sel.gcpPath;
  const setGcpPath = (p: string) => session.chooseFile(p);

  useEffect(() => {
    fetchJson<StagedFrames>(`/jobs/${jobId}/frames`).then(setStaged).catch((e) => setErrors([String(e)]));
  }, [jobId]);

  async function submit() {
    setBusy(true);
    setErrors([]);
    setWarnings([]);
    try {
      await fetchJson(`/jobs/${jobId}/gcp`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gcpPath }),
      });
      onSubmitted();
    } catch (e) {
      let detail: any = null;
      if (e instanceof ApiError) {
        try { detail = JSON.parse(e.message)?.detail; } catch { /* plain text */ }
      }
      setErrors(detail?.errors ?? [typeof detail === "string" ? detail : String(e)]);
      setWarnings(detail?.warnings ?? []);
    } finally {
      setBusy(false);
    }
  }

  const first = staged?.frames[0];
  return (
    <Card>
      <h2>Add ground control points</h2>
      <ol style={{ fontSize: 12, lineHeight: 1.6, paddingLeft: 18, margin: "0 0 10px 0" }}>
        <li>Open the staged frames ({staged ? staged.frames.length : "…"} images{first ? `, ${first.width}x${first.height} px` : ""}). Do not rename, edit, add or remove files there.</li>
        <li>In an external tool, mark each surveyed marker in at least 3 frames and export <code>gcp_list.txt</code> in OpenDroneMap format: a first line <code>EPSG:&lt;code&gt;</code>, <code>WGS84 UTM &lt;zone&gt;&lt;N|S&gt;</code> or a <code>+proj</code> string, then <code>geo_x geo_y geo_z im_x im_y image_name [name]</code> per observation, using these exact file names.</li>
        <li>Every point in the file is used as <strong>control</strong>. Leave checkpoints out: the engine has no checkpoint role, and control residuals are not independent accuracy.</li>
      </ol>
      {staged && <div className="muted" style={{ fontSize: 11, marginBottom: 8, wordBreak: "break-all" }}>{staged.framesDir}</div>}
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        {staged && staged.frames.length > 0 && (
          <Button onClick={() => setTagging(!tagging)}>{tagging ? "Close frame tagger" : "Open frame tagger"}</Button>
        )}
        {window.dt?.openJobFrames && <Button onClick={() => void window.dt?.openJobFrames?.(jobId)}>Open frames folder</Button>}
        {window.dt?.pickGcp ? (
          <Button onClick={async () => { const p = await window.dt?.pickGcp?.(); if (p) setGcpPath(p); }}>Choose gcp_list.txt</Button>
        ) : (
          <input type="text" value={gcpPath} onChange={(e) => setGcpPath(e.target.value)} placeholder="Path to gcp_list.txt" aria-label="Path to gcp_list.txt" />
        )}
        <Button variant="primary" disabled={!gcpPath || busy} onClick={() => void submit()}>
          {busy ? "Validating…" : "Validate and continue"}
        </Button>
      </div>
      {tagging && staged && <GcpTagger jobId={jobId} frames={staged.frames} session={session} />}
      {gcpPath && <div style={{ fontSize: 11, marginTop: 6, wordBreak: "break-all" }}>{gcpPath}</div>}
      {errors.length > 0 && (
        <ul role="alert" style={{ color: "var(--text-danger)", fontSize: 12, marginTop: 8 }}>
          {errors.map((m, i) => <li key={i}>{m}</li>)}
        </ul>
      )}
      {warnings.length > 0 && (
        <ul style={{ color: "#eab308", fontSize: 12 }}>{warnings.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
    </Card>
  );
}

function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  if (m >= 60) {
    const h = Math.floor(m / 60);
    const remM = m % 60;
    return `${h}h ${remM.toString().padStart(2, "0")}m ${s.toString().padStart(2, "0")}s`;
  }
  return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
}

export default function Processing() {
  const { id } = useParams();
  const nav = useNavigate();
  const { job, refresh } = useProject(id);
  const { events, latest } = useJobEvents(id);
  const logRef = useRef<HTMLDivElement>(null);
  const [showConsole, setShowConsole] = useState(false);
  const [elapsed, setElapsed] = useState(0);

  const stage = latest?.stage ?? job?.stage ?? "queued";
  const percent = latest?.percent ?? job?.percent ?? 0;
  const message = latest?.message ?? job?.message ?? "Waiting";
  const extract = job?.extract;
  const steps = useMemo(() => PIPELINE.filter((s) => !s.gcpOnly || job?.pauseForGcp), [job?.pauseForGcp]);
  const idx = stageIndex(steps.map((s) => s.id), stage);

  // Track elapsed time
  useEffect(() => {
    const isTerminal = stage === "ready" || stage === "error" || stage === "cancelled";
    if (isTerminal && job?.durationSeconds !== undefined && job.durationSeconds > 0) {
      setElapsed(Math.round(job.durationSeconds));
      return;
    }
    const startStr = job?.startedAt || job?.createdAt;
    if (!startStr) return;
    const startTime = new Date(startStr).getTime();

    const updateTimer = () => {
      const isTerm = stage === "ready" || stage === "error" || stage === "cancelled";
      if (isTerm) {
        if (job?.durationSeconds !== undefined && job.durationSeconds > 0) {
          setElapsed(Math.round(job.durationSeconds));
        } else if (job?.completedAt || job?.updatedAt) {
          const endTime = new Date((job.completedAt || job.updatedAt)!).getTime();
          setElapsed(Math.max(0, Math.round((endTime - startTime) / 1000)));
        }
      } else {
        const now = Date.now();
        setElapsed(Math.max(0, Math.round((now - startTime) / 1000)));
      }
    };

    updateTimer();
    const interval = setInterval(updateTimer, 1000);
    return () => clearInterval(interval);
  }, [job?.startedAt, job?.createdAt, job?.completedAt, job?.updatedAt, job?.durationSeconds, stage]);

  // Auto-scroll log
  useEffect(() => {
    logRef.current?.scrollTo(0, logRef.current.scrollHeight);
  }, [events, showConsole]);

  // Auto-navigate to viewer when complete
  useEffect(() => {
    if (stage === "ready" && id && job?.hasModel) {
      const timer = setTimeout(() => {
        nav(`/viewer/${id}`, { replace: true });
      }, 1200);
      return () => clearTimeout(timer);
    }
  }, [stage, id, nav, job?.hasModel]);

  async function cancel() {
    if (!id) return;
    if (!window.confirm("Cancel this reconstruction? Frames already extracted stay on disk.")) return;
    await fetchJson(`/jobs/${id}/cancel`, { method: "POST" });
    await refresh();
  }

  const currentStageInfo = useMemo(() => {
    return PIPELINE.find((p) => p.id === stage) ?? { label: stage, desc: message };
  }, [stage, message]);

  return (
    <main className="page">
      <div className="container">
        {/* Top Header */}
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 16 }}>
          <div>
            <h1 style={{ marginBottom: 2 }}>Processing Reconstruction</h1>
            <div style={{ display: "flex", gap: 12, alignItems: "center" }}>
              <span className="muted" style={{ fontSize: 13, fontWeight: 500 }}>{job?.name || id}</span>
              <span className="badge badge-active" style={{ fontSize: 11 }}>
                {formatDuration(elapsed)} {stage === "ready" ? "duration" : "elapsed"}
              </span>
              <span className="muted" style={{ fontSize: 11 }}>
                Preset: <strong>{job?.preset || "default"}</strong>
              </span>
            </div>
          </div>
          <div className="row" style={{ gap: 8 }}>
            {stage !== "error" && stage !== "cancelled" && stage !== "ready" && (
              <Button variant="danger" onClick={() => void cancel()}>Cancel Job</Button>
            )}
            {stage === "ready" && (
              <Button variant="primary" onClick={() => nav(`/viewer/${id}`)}>Open 3D Viewer</Button>
            )}
            <Button onClick={() => nav("/projects")}>Projects List</Button>
          </div>
        </div>

        {/* Primary Progress Status Card */}
        <Card>
          <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 8, alignItems: "baseline" }}>
            <div>
              <strong style={{ fontSize: 15, color: "var(--text-primary)" }}>
                {currentStageInfo.label}
              </strong>
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
                {message || currentStageInfo.desc}
              </div>
            </div>
            <div style={{ fontSize: 18, fontWeight: 700, color: "var(--color-primary)", fontFamily: "var(--font-mono)" }}>
              {Math.round(percent)}%
            </div>
          </div>

          <ProgressBar percent={percent} label="" />

          {job?.gcp?.status === "submitted" && (
            <div style={{ fontSize: 12, marginTop: 10, color: "var(--text-secondary)" }}>
              GCP file: {job.gcp.pointCount} control points, {job.gcp.observationCount} observations in {job.gcp.framesReferenced} frames, CRS <code>{job.gcp.crsHeader}</code>. Checkpoints: none (all points are control).
              {(job.gcp.warnings ?? []).map((w: string, i: number) => <div key={i} style={{ color: "#eab308" }}>{w}</div>)}
            </div>
          )}

          {(stage === "error" || stage === "cancelled") && (
            <div style={{
              background: "rgba(231, 76, 60, 0.1)",
              border: "1px solid rgba(231, 76, 60, 0.3)",
              borderRadius: "var(--radius)",
              padding: 12,
              marginTop: 12,
            }}>
              <p style={{ color: "var(--text-danger)", margin: 0, fontSize: 13 }}>
                {job?.errorCode ? <strong>{job.errorCode}: </strong> : null}
                {latest?.message || job?.error || "Processing halted."}
              </p>
              {stage === "error" && (
                <div style={{ marginTop: 10 }}>
                  <Button onClick={() => nav("/projects/new")}>Retry in New Project</Button>
                </div>
              )}
            </div>
          )}
        </Card>

        {stage === "awaiting_gcp" && id && <GcpPanel jobId={id} onSubmitted={() => void refresh()} />}

        {/* 2-Column Details Layout */}
        <div className="grid-2">
          {/* Stage Timeline */}
          <Card>
            <h2>Pipeline Stages</h2>
            <ul className="timeline">
              {steps.map((s, i) => {
                let cls = "";
                let state: "pending" | "done" | "current" | "error" = "pending";
                if (idx < 0) {
                  cls = "";
                  state = stage === "error" && i === Math.max(0, Math.abs(idx)) ? "error" : "pending";
                } else if (i < idx || stage === "ready") {
                  cls = "done";
                  state = "done";
                } else if (i === idx) {
                  cls = "current";
                  state = "current";
                }
                return (
                  <li key={s.id} className={cls} style={{ display: "flex", alignItems: "flex-start", gap: 8, padding: "6px 0" }}>
                    <span style={{ width: 18, height: 18, display: "inline-flex", alignItems: "center", justifyContent: "center", flexShrink: 0, marginTop: 1 }}>
                      {state === "done" ? (
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <polyline points="20 6 9 17 4 12" />
                        </svg>
                      ) : state === "error" ? (
                        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                          <line x1="18" y1="6" x2="6" y2="18" />
                          <line x1="6" y1="6" x2="18" y2="18" />
                        </svg>
                      ) : state === "current" ? (
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
                          <circle cx="12" cy="12" r="9" />
                          <circle cx="12" cy="12" r="3" fill="currentColor" />
                        </svg>
                      ) : (
                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                          <circle cx="12" cy="12" r="8" />
                        </svg>
                      )}
                    </span>
                    <div style={{ flex: 1 }}>
                      <div style={{ fontWeight: i === idx ? 600 : 400 }}>{s.label}</div>
                      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{s.desc}</div>
                    </div>
                  </li>
                );
              })}
            </ul>
          </Card>

          {/* Extract Stats and Real-time Console */}
          <div>
            <Card>
              <h2>Extraction & Photogrammetry Stats</h2>
              <div className="stat-row">
                <span className="stat-label">Video duration</span>
                <span className="stat-value">{extract?.duration != null ? `${extract.duration.toFixed(1)} s` : "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Resolution</span>
                <span className="stat-value">{extract?.resolution ?? "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Raw decoded frames</span>
                <span className="stat-value">{extract?.rawFrames ?? "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Sharp retained frames</span>
                <span className="stat-value" style={{ fontWeight: 600 }}>{extract?.retainedFrames ?? job?.frameCount ?? "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Filtered for blur</span>
                <span className="stat-value">{extract?.droppedBlur ?? "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Filtered duplicates</span>
                <span className="stat-value">{extract?.droppedDuplicates ?? "—"}</span>
              </div>
              <div className="stat-row">
                <span className="stat-label">GPS telemetry tagged</span>
                <span className="stat-value" style={{ color: (extract?.geotaggedFrames ?? job?.geotagged ?? 0) > 0 ? "var(--color-primary)" : "inherit" }}>
                  {extract?.geotaggedFrames ?? job?.geotagged ?? 0} / {extract?.retainedFrames ?? job?.frameCount ?? "—"}
                </span>
              </div>
              <div className="stat-row">
                <span className="stat-label">Dynamic masking</span>
                <span className="stat-value">{extract?.masksGenerated ? `${extract.masksGenerated} masks applied` : "Disabled"}</span>
              </div>
            </Card>

            {/* Live Log / Diagnostic Console */}
            <Card>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <h2 style={{ margin: 0 }}>Activity Log</h2>
                <button
                  type="button"
                  className="btn btn-ghost"
                  style={{ fontSize: 11, padding: "3px 8px" }}
                  onClick={() => setShowConsole(!showConsole)}
                >
                  {showConsole ? "Collapse Diagnostic Log" : "Expand Diagnostic Log"}
                </button>
              </div>

              <div
                className="log-panel"
                ref={logRef}
                style={{
                  height: showConsole ? 380 : 190,
                  transition: "height 0.2s ease-in-out",
                }}
              >
                {events.length === 0 && (
                  <span style={{ color: "var(--text-muted)" }}>Waiting for pipeline events…</span>
                )}
                {events.map((e, i) => (
                  <div key={i} style={{ padding: "1px 0" }}>
                    <span className="log-ts">{formatLocalTime(e.ts)}</span>
                    <span className="log-stage">{e.stage}</span>
                    <span style={{ color: "var(--text-muted)", marginRight: 6, fontSize: 11 }}>
                      {Math.round(e.percent)}%
                    </span>
                    <span>{e.message}</span>
                  </div>
                ))}
              </div>
            </Card>
          </div>
        </div>
      </div>
    </main>
  );
}
