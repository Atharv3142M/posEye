import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, errorText, fetchJson, formatDuration, formatLocalTime } from "../api";
import Button from "../components/Button";
import GcpTagger from "../components/GcpTagger";
import StatusBadge from "../components/StatusBadge";
import { toast } from "../components/Toast";
import { ExportSession, type ExportResult } from "../utils/gcpTagger";
import { useProject } from "../hooks/useProject";
import { useJobEvents } from "../hooks/useWebSocket";
import { hasEnded, QUALITY, RESUME, STAGES, stoppedAt } from "../utils/stages";

type StagedFrames = { framesDir: string; frames: Array<{ name: string; width: number; height: number }> };

const FILES = [
  { role: "control", name: "gcp_list.txt", label: "Control points" },
  { role: "checkpoint", name: "checkpoints.txt", label: "Checkpoints" },
] as const;

/** Opt-in pause for surveyed points: show the staged frames, take the point files, report validation. */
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
  const { gcpPath, checkPath } = session.sel;

  useEffect(() => {
    fetchJson<StagedFrames>(`/jobs/${jobId}/frames`).then(setStaged).catch((e) => setErrors([errorText(e)]));
  }, [jobId]);

  async function submit() {
    setBusy(true);
    setErrors([]);
    setWarnings([]);
    try {
      await fetchJson(`/jobs/${jobId}/gcp`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gcpPath, checkPath }),
      });
      onSubmitted();
    } catch (e) {
      let detail: any = null;
      if (e instanceof ApiError) {
        try { detail = JSON.parse(e.message)?.detail; } catch { /* plain text */ }
      }
      setErrors(detail?.errors ?? [errorText(e)]);
      setWarnings(detail?.warnings ?? []);
    } finally {
      setBusy(false);
    }
  }

  const first = staged?.frames[0];
  return (
    <section className="notice" style={{ marginTop: 20 }}>
      <h2>Add surveyed points <span className="muted">(experimental)</span></h2>
      <ol style={{ margin: "8px 0 12px", maxWidth: 820 }}>
        <li>Open the staged frames ({staged ? staged.frames.length : "…"} images{first ? `, ${first.width}x${first.height} px` : ""}). Do not rename, edit, add or remove files there.</li>
        <li>Mark each surveyed point in at least 3 frames with the frame tagger, or in another tool that writes OpenDroneMap’s format: a first line <code>EPSG:&lt;code&gt;</code>, <code>WGS84 UTM &lt;zone&gt;&lt;N|S&gt;</code> or a <code>+proj</code> string, then <code>geo_x geo_y geo_z im_x im_y image_name [name]</code> for each mark.</li>
        <li><strong>Control</strong> points (<code>gcp_list.txt</code>) align the model. The engine asks for at least 3, better 5 or more, spread over the whole area.</li>
        <li><strong>Checkpoints</strong> (<code>checkpoints.txt</code>) are kept from the engine. Afterwards posEye measures how far off the model is there. Choose them before you see a result, spread between the control points. Without control points they test the drone’s GPS.</li>
      </ol>
      {staged && <div className="muted path" style={{ marginBottom: 8 }}>{staged.framesDir}</div>}
      <div className="row">
        {staged && staged.frames.length > 0 && (
          <Button onClick={() => setTagging(!tagging)}>{tagging ? "Close frame tagger" : "Open frame tagger"}</Button>
        )}
        {window.dt?.openJobFrames && <Button onClick={() => void window.dt?.openJobFrames?.(jobId)}>Open frames folder</Button>}
        {window.dt?.pickGcp ? (
          FILES.map(({ role, name }) => (
            <Button key={role} onClick={async () => { const p = await window.dt?.pickGcp?.(); if (p) session.chooseFile(p, role); }}>Choose {name}</Button>
          ))
        ) : (
          FILES.map(({ role, name }) => (
            <input key={role} type="text" value={role === "control" ? gcpPath : checkPath} onChange={(e) => session.chooseFile(e.target.value, role)} placeholder={`Path to ${name}`} aria-label={`Path to ${name}`} />
          ))
        )}
        <Button variant="primary" disabled={!(gcpPath || checkPath) || busy} onClick={() => void submit()}>
          {busy ? "Validating…" : "Validate and continue"}
        </Button>
      </div>
      {tagging && staged && <GcpTagger jobId={jobId} frames={staged.frames} session={session} />}
      {(gcpPath || checkPath) && (
        <dl className="facts" style={{ marginTop: 10, alignItems: "baseline" }}>
          {FILES.map(({ role, label }) => {
            const path = role === "control" ? gcpPath : checkPath;
            return (
              <div key={role} style={{ display: "contents" }}>
                <dt>{label}</dt>
                <dd>{path ? <><span className="path">{path}</span> <Button variant="ghost" aria-label={`Do not use ${label.toLowerCase()}`} onClick={() => session.chooseFile("", role)}>Remove</Button></>
                  : role === "control" ? "None. The drone’s GPS places the model" : "None. The model’s accuracy will not be checked"}</dd>
              </div>
            );
          })}
        </dl>
      )}
      {errors.length > 0 && (
        <ul role="alert" className="danger" style={{ marginTop: 8 }}>
          {errors.map((m, i) => <li key={i}>{m}</li>)}
        </ul>
      )}
      {warnings.length > 0 && (
        <ul className="warn">{warnings.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
    </section>
  );
}

const ICONS = {
  done: <path d="M4 8.5l2.5 2.5L12 5.5" />,
  current: <><circle cx="8" cy="8" r="6" /><circle cx="8" cy="8" r="2.5" fill="currentColor" /></>,
  failed: <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />,
  pending: <circle cx="8" cy="8" r="4" />,
};

export default function Processing() {
  const { id } = useParams();
  const nav = useNavigate();
  const { job, error, refresh } = useProject(id);
  const [attempt, setAttempt] = useState(0);
  const [resuming, setResuming] = useState(false);
  const { events, latest } = useJobEvents(id, attempt);
  const log = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState(Date.now());

  const stage = latest?.stage ?? job?.stage ?? "queued";
  const percent = latest?.percent ?? job?.percent ?? 0;
  const ended = hasEnded(stage);
  const steps = useMemo(
    () => STAGES.filter((s) => s.id !== "awaiting_gcp" || job?.pauseForGcp).filter((s) => s.id !== "masking" || events.some((e) => e.stage === "masking")),
    [job?.pauseForGcp, events],
  );
  const order = steps.map((s) => s.id);
  const at = ended && stage !== "ready" ? stoppedAt(order, events) : order.indexOf(stage);

  // Frame counts, errors and timings live on the job, not in the event stream.
  useEffect(() => { void refresh(); }, [stage, refresh]);

  useEffect(() => {
    if (ended) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [ended]);

  useEffect(() => {
    // Follow new lines unless the reader has scrolled up.
    const el = log.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 80) el.scrollTop = el.scrollHeight;
  }, [events]);

  useEffect(() => {
    if (stage !== "ready" || !id || !job?.hasModel) return;
    const timer = setTimeout(() => nav(`/viewer/${id}`, { replace: true }), 1200);
    return () => clearTimeout(timer);
  }, [stage, id, nav, job?.hasModel]);

  async function cancel() {
    if (!window.confirm("Cancel this project?\n\nPrepared frames are kept, so you can resume later. A reconstruction that is running now would start from its beginning.")) return;
    try {
      await fetchJson(`/jobs/${id}/cancel`, { method: "POST" });
    } catch (err) {
      toast(`Could not cancel. ${errorText(err)}`, "err");
    }
    await refresh();
  }

  async function resume() {
    setResuming(true);
    try {
      await fetchJson(`/jobs/${id}/resume`, { method: "POST" });
      await refresh();
      setAttempt((n) => n + 1);
    } catch (err) {
      toast(`Could not resume. ${errorText(err)}`, "err");
      await refresh();
    } finally {
      setResuming(false);
    }
  }

  const elapsed = ended ? job?.durationSeconds : job?.startedAt ? Math.max(0, (now - new Date(job.startedAt).getTime()) / 1000) : undefined;
  const extract = job?.extract;
  const kept = extract?.retainedFrames ?? job?.frameCount;
  const facts: Array<[string, string | number | null | undefined]> = [
    ["Video", extract?.resolution && `${extract.resolution.replace("x", " × ")}${extract.duration ? `, ${Math.round(extract.duration)} s` : ""}`],
    ["Frames used", kept ? (extract?.rawFrames ? `${kept} of ${extract.rawFrames}` : kept) : null],
    ["Removed as blurred", extract?.droppedBlur],
    ["Removed as duplicates", extract?.droppedDuplicates],
    ["Frames with GPS", kept ? `${extract?.geotaggedFrames ?? job?.geotagged ?? 0} of ${kept}` : null],
    ["Quality", QUALITY[job?.preset ?? ""]],
  ];

  if (!job) {
    return <main className="page">{error ? <p className="notice is-danger" role="alert">Could not open this project. {error}</p> : <p className="muted">Opening project…</p>}</main>;
  }

  return (
    <main className="page">
      <div className="container">
        <header className="page-head">
          <div>
            <h1>{job.name || id}</h1>
            <p className="muted"><StatusBadge stage={stage} />{elapsed ? `, ${formatDuration(elapsed)}` : ""}</p>
          </div>
          {!ended && <Button variant="danger" onClick={() => void cancel()}>Cancel</Button>}
          {stage === "ready" && <Button variant="primary" onClick={() => nav(`/viewer/${id}`)}>Open 3D model</Button>}
        </header>

        {!ended && (
          <>
            <div className="spread" style={{ marginBottom: 6 }}>
              <strong>{steps[at]?.label ?? "Working"}</strong>
              <strong>{Math.round(percent)}%</strong>
            </div>
            <div className="track" role="progressbar" aria-label="Processing" aria-valuenow={Math.round(percent)} aria-valuemin={0} aria-valuemax={100}>
              <i style={{ width: `${percent}%` }} />
            </div>
          </>
        )}

        {ended && stage !== "ready" && (
          <div className={`notice${stage === "cancelled" ? "" : " is-danger"}`} role="alert">
            <p className="path">{stage === "cancelled" ? "This project was cancelled before it finished." : job.error || latest?.message || job.message}</p>
            {job.resumeFrom && <p style={{ marginTop: 8 }}>{RESUME[job.resumeFrom]}</p>}
            <div className="row" style={{ marginTop: 10 }}>
              {job.resumeFrom && <Button variant="primary" disabled={resuming} onClick={() => void resume()}>{resuming ? "Resuming…" : "Resume"}</Button>}
              <Button onClick={() => nav("/projects/new", { state: { again: job } })}>Start again with these settings</Button>
              <Link to={`/logs/${id}`}>View log</Link>
              {job.errorCode && <span className="muted small">Error code {job.errorCode}</span>}
            </div>
          </div>
        )}

        {job.gcp?.status === "submitted" && (
          <div className="notice" style={{ marginTop: 16 }}>
            {job.gcp.pointCount > 0 && <p>{job.gcp.pointCount} control points with {job.gcp.observationCount} marks in {job.gcp.framesReferenced} frames, coordinate system <code>{job.gcp.crsHeader}</code>.</p>}
            <p>{job.gcp.check
              ? `${job.gcp.check.pointCount} checkpoints with ${job.gcp.check.observationCount} marks, kept from the engine and measured at the end.`
              : "No checkpoints, so the model’s accuracy will not be checked."}</p>
            {(job.gcp.warnings ?? []).map((w: string) => <p key={w} className="warn">{w}</p>)}
          </div>
        )}

        {stage === "awaiting_gcp" && id && <GcpPanel jobId={id} onSubmitted={() => void refresh()} />}

        <div className={events.length || !ended ? "processing" : "section"}>
          {(events.length > 0 || !ended) && <ol className="stages" aria-label="Processing stages">
            {steps.map((s, i) => {
              const state = stage === "ready" || i < at ? "done" : i > at ? "pending" : ended ? "failed" : "current";
              return (
                <li key={s.id} className={state} aria-current={state === "current" ? "step" : undefined}>
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label={state}>{ICONS[state]}</svg>
                  {s.label}
                </li>
              );
            })}
          </ol>}

          <div className="stack" style={{ gap: 20 }}>
            <dl className="facts">
              {facts.filter(([, value]) => value != null && value !== "").map(([label, value]) => <div key={label} style={{ display: "contents" }}><dt>{label}</dt><dd>{value}</dd></div>)}
            </dl>
            {(events.length > 0 || !ended) && <div className="log" ref={log} tabIndex={0} role="log" aria-label="Activity" aria-live="off">
              {events.length === 0 && <span className="muted">Waiting for the first update…</span>}
              {events.map((e, i) => <div key={i}><time>{formatLocalTime(e.ts)}</time>{e.message}</div>)}
            </div>}
          </div>
        </div>
      </div>
    </main>
  );
}
