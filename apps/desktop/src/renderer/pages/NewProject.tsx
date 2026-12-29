import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { errorText, fetchJson, type Job, type SystemStatus } from "../api";
import Button from "../components/Button";
import { useEngine } from "../hooks/useEngine";
import { QUALITY } from "../utils/stages";
import { preflight, type Telemetry, type Video } from "../utils/preflight";

const PRESETS = [
  { id: "fast", label: "Fast", detail: "Rough draft to check coverage. No elevation models or report." },
  { id: "balanced", label: "Balanced", detail: "Good default. Adds a surface elevation model." },
  { id: "high", label: "High", detail: "More detail, plus a terrain elevation model. Much slower." },
  { id: "ultra", label: "Ultra", detail: "Full image resolution. Needs the most memory and time." },
];

const fileName = (path: string) => path.split(/[\\/]/).pop();
const gb = (bytes: number) => `${(bytes / 1024 ** 3).toFixed(1)} GB`;

type DiskPlan = { lowBytes: number; highBytes: number; freeBytes: number; verdict: "ok" | "warn" | "refuse"; message: string };

type CaptureItem = { id: string; label: string; status: "ok" | "warn" | "unknown"; detail: string; advice: string | null };
type CaptureResult = { checks: CaptureItem[]; warnings: number; sampledFrames: number; confidence: string };

/** Runs a check on the service for `path`, ignoring an answer that arrives after another file was chosen. */
function useFileCheck<T>(path: string, endpoint: string, field: string) {
  const [state, setState] = useState<{ result: T | null; error: string | null }>({ result: null, error: null });
  useEffect(() => {
    setState({ result: null, error: null });
    if (!path) return;
    let current = true;
    fetchJson<T>(endpoint, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ [field]: path }) })
      .then((result) => current && setState({ result, error: null }))
      .catch((err) => current && setState({ result: null, error: errorText(err) }));
    return () => { current = false; };
  }, [path, endpoint, field]);
  return state;
}

export default function NewProject() {
  const nav = useNavigate();
  const engine = useEngine();
  const again = (useLocation().state as { again?: Job } | null)?.again;
  const [name, setName] = useState(again?.name ?? "");
  const [description, setDescription] = useState(again?.description ?? "");
  const [videoPath, setVideoPath] = useState(again?.videoPath ?? "");
  const [srtPath, setSrtPath] = useState(again?.srtPath ?? "");
  const [preset, setPreset] = useState(again ? QUALITY[again.preset]?.toLowerCase() : localStorage.getItem("dt-preset") || "balanced");
  const [fps, setFps] = useState(String(again?.fps ?? (localStorage.getItem("dt-fps") || 3)));
  const [blur, setBlur] = useState(String(again?.blurThreshold ?? (localStorage.getItem("dt-blur") || 40)));
  const [masks, setMasks] = useState(false);
  const [pauseForGcp, setPauseForGcp] = useState(again?.pauseForGcp ?? false);
  const [sys, setSys] = useState<SystemStatus | null>(null);
  const [over, setOver] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [capture, setCapture] = useState<{ result: CaptureResult | null; error: string | null; busy: boolean }>({ result: null, error: null, busy: false });
  const [captureReason, setCaptureReason] = useState("");

  const video = useFileCheck<Video>(videoPath, "/probe/video", "videoPath");
  const telemetry = useFileCheck<Telemetry>(srtPath, "/probe/telemetry", "srtPath");

  useEffect(() => {
    void fetchJson<SystemStatus>("/system/status").then(setSys).catch(() => {});
  }, []);

  // Measured on frames of the flight itself, so it runs once a readable video is chosen.
  useEffect(() => {
    setCaptureReason("");
    if (!videoPath) {
      setCapture({ result: null, error: null, busy: false });
      return;
    }
    let current = true;
    setCapture({ result: null, error: null, busy: true });
    fetchJson<CaptureResult>("/probe/capture", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ videoPath, srtPath: srtPath || null }) })
      .then((result) => current && setCapture({ result, error: null, busy: false }))
      .catch((err) => current && setCapture({ result: null, error: errorText(err), busy: false }));
    return () => { current = false; };
  }, [videoPath, srtPath]);

  // Approximate space the project needs while it runs, checked against the free space on the projects drive.
  const [disk, setDisk] = useState<{ plan: DiskPlan | null; busy: boolean; error: string | null }>({ plan: null, busy: false, error: null });
  const fpsValue = Number(fps) > 0 ? Number(fps) : 3;
  useEffect(() => {
    if (!videoPath) {
      setDisk({ plan: null, busy: false, error: null });
      return;
    }
    let current = true;
    setDisk({ plan: null, busy: true, error: null });
    fetchJson<{ estimate: DiskPlan | null }>("/probe/disk", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ videoPath, fps: fpsValue }) })
      .then((res) => current && setDisk({ plan: res.estimate, busy: false, error: null }))
      .catch((err) => current && setDisk({ plan: null, busy: false, error: errorText(err) }));
    return () => { current = false; };
  }, [videoPath, fpsValue]);
  const diskRefused = disk.plan?.verdict === "refuse";

  const captureWarnings = capture.result?.warnings ?? 0;
  const needsReason = captureWarnings > 0;

  const checks = preflight({
    video: video.result, videoError: video.error, fps: Number(fps),
    telemetry: telemetry.result, telemetryError: telemetry.error, hasSrt: Boolean(srtPath),
    freeGb: sys?.diskFreeGb ?? null, engine,
  });
  const ready = Boolean(video.result) && !checks.some((c) => c.tone === "danger") && !diskRefused && (!needsReason || captureReason.trim().length > 0);

  function chooseVideo(path: string) {
    setVideoPath(path);
    setSrtPath(""); // telemetry belongs to one flight; keeping it would geotag the new video with the old route
    setError(null);
  }

  async function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setOver(false);
    const files = [...e.dataTransfer.files].map((f) => window.dt?.pathForFile(f) || f.name);
    const dropped = files.find((p) => /\.(mp4|mov|mkv|avi)$/i.test(p));
    const srt = files.find((p) => /\.srt$/i.test(p));
    // The engine reads only files the user chose, so record the drop before probing it.
    await window.dt?.grantImports?.([dropped, srt].filter((p): p is string => Boolean(p)));
    if (dropped) chooseVideo(dropped);
    if (srt) setSrtPath(srt);
    setError(dropped || srt ? null : "Drop an MP4, MOV, MKV or AVI video, or an SRT telemetry file.");
  }

  async function start(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setStarting(true);
    try {
      const job = await fetchJson<Job>("/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: name || undefined,
          description: description || undefined,
          videoPath,
          srtPath: srtPath || null,
          preset,
          generateMasks: masks,
          pauseForGcp,
          fps: Number(fps),
          blurThreshold: Number(blur),
          ...(capture.result ? { captureCheck: { warnings: captureWarnings, reason: captureReason.trim() } } : {}),
        }),
      });
      nav(`/processing/${job.id}`);
    } catch (err) {
      setError(errorText(err));
      setStarting(false);
    }
  }

  return (
    <main className="page">
      <div className="container">
        <header className="page-head"><h1>New project</h1></header>
        <form className="import" onSubmit={(e) => void start(e)}>
          <div>
            <section className="section">
              <h2>Video</h2>
              <button
                type="button"
                className={`drop-zone${over ? " over" : ""}`}
                onDragOver={(e) => { e.preventDefault(); setOver(true); }}
                onDragLeave={() => setOver(false)}
                onDrop={onDrop}
                onClick={() => void window.dt?.pickVideo().then((p) => p && chooseVideo(p))}
              >
                <strong>{videoPath ? fileName(videoPath) : "Choose a video, or drop it here"}</strong>
                <span className="muted small">{videoPath || "MP4, MOV, MKV or AVI. You can drop the SRT file together with it."}</span>
              </button>
              {!window.dt && (
                <input type="text" value={videoPath} onChange={(e) => chooseVideo(e.target.value)} aria-label="Video path" placeholder="C:\path\to\flight.mp4" style={{ marginTop: 8 }} />
              )}
            </section>

            <section className="section">
              <h2>Telemetry</h2>
              <p className="muted" style={{ marginBottom: 10 }}>The SRT file your drone saved next to the video. Its GPS positions give the model scale and location.</p>
              <div className="row">
                <Button type="button" onClick={() => void window.dt?.pickSrt().then((p) => p && setSrtPath(p))}>{srtPath ? "Change file" : "Choose SRT file"}</Button>
                {srtPath && <Button type="button" variant="ghost" onClick={() => setSrtPath("")}>Remove</Button>}
                {srtPath && <span className="path">{fileName(srtPath)}</span>}
              </div>
            </section>

            <section className="section">
              <h2 id="quality">Quality</h2>
              <div className="presets" role="radiogroup" aria-labelledby="quality">
                {PRESETS.map((p) => (
                  <label key={p.id}>
                    <input type="radio" name="preset" checked={preset === p.id} onChange={() => setPreset(p.id)} />
                    <strong>{p.label}</strong>
                    {p.detail}
                  </label>
                ))}
              </div>
            </section>

            <section className="section stack">
              <label className="field">
                Project name
                <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder={videoPath ? fileName(videoPath) : "Uses the video’s file name if empty"} />
              </label>
              <label className="field">
                Notes
                <textarea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
              </label>
            </section>

            <section className="section">
              <details>
                <summary>Frame and ground control options</summary>
                <div className="stack" style={{ marginTop: 14, maxWidth: 520 }}>
                  <label className="field">
                    Frames per second to extract
                    <input type="number" required step="0.5" min="0.5" max="5" value={fps} onChange={(e) => setFps(e.target.value)} />
                    <small>More frames improve overlap on fast flights and take longer to process.</small>
                  </label>
                  <label className="field">
                    Sharpness threshold
                    <input type="number" required min="0" value={blur} onChange={(e) => setBlur(e.target.value)} />
                    <small>Frames scoring below this are dropped as blurred. Lower it if too many frames are removed.</small>
                  </label>
                  {sys?.masksAvailable && (
                    <label className="check">
                      <input type="checkbox" checked={masks} onChange={(e) => setMasks(e.target.checked)} />
                      <span>Mask moving objects</span>
                    </label>
                  )}
                  <label className="check">
                    <input type="checkbox" checked={pauseForGcp} onChange={(e) => setPauseForGcp(e.target.checked)} />
                    <span>
                      Pause to add surveyed points (experimental)
                      <small>Processing stops after the frames are ready, so you can mark control points and checkpoints on them.</small>
                    </span>
                  </label>
                </div>
              </details>
            </section>
          </div>

          <aside className="preflight" aria-labelledby="preflight">
            <h2 id="preflight">Before you start</h2>
            <div className="preflight-body">
            <ul aria-live="polite">
              {checks.map((c) => (
                <li key={c.label}>
                  <i className={`dot ${c.tone}`} aria-hidden="true" />
                  <strong>{c.label}</strong>
                  <span>{c.detail}</span>
                </li>
              ))}
            </ul>
            <section aria-labelledby="disk-head" className="stack" style={{ marginTop: 16 }}>
              <h3 id="disk-head">Disk space</h3>
              {disk.busy && <p className="muted small" role="status">Estimating the space needed…</p>}
              {disk.error && <p className="muted small">The space needed could not be estimated: {disk.error}</p>}
              {!disk.busy && !disk.error && videoPath && !disk.plan && <p className="muted small">The video could not be read, so the space needed is not estimated.</p>}
              {disk.plan && (
                <>
                  <p className="small">
                    Needs about {gb(disk.plan.lowBytes)} to {gb(disk.plan.highBytes)} while it runs.{" "}
                    <strong>{gb(disk.plan.freeBytes)} free</strong> on the projects drive.
                  </p>
                  <p className="muted small">The estimate is approximate. It is high by design, because the filters remove some frames.</p>
                  {disk.plan.verdict === "refuse" && <p role="alert" className="danger small">{disk.plan.message}</p>}
                  {disk.plan.verdict === "warn" && <p role="status" className="small"><i className="dot warn" aria-hidden="true" /> {disk.plan.message}</p>}
                </>
              )}
            </section>
            <section aria-labelledby="capture-head" className="stack" style={{ marginTop: 16 }}>
              <h3 id="capture-head">Flight check</h3>
              {capture.busy && <p className="muted small" role="status">Measuring the flight…</p>}
              {capture.error && <p className="muted small">The flight could not be measured: {capture.error}</p>}
              {capture.result && (
                <>
                  <p className="muted small">{capture.result.sampledFrames} frame pairs from the flight. Heuristic, not a prediction of the model.</p>
                  <ul>
                    {capture.result.checks.filter((c) => c.id !== "gps" || Boolean(srtPath)).map((c) => (
                      <li key={c.id}>
                        <i className={`dot ${c.status === "warn" ? "warn" : c.status === "ok" ? "ok" : ""}`} aria-hidden="true" />
                        <strong>{c.label}</strong>
                        <span>{c.detail}{c.advice ? ` ${c.advice}` : ""}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {needsReason && (
                <label className="field">
                  Why start anyway?
                  <textarea rows={2} required value={captureReason} onChange={(e) => setCaptureReason(e.target.value)} />
                  <small>The reason is saved with the project record, so you can see later why it was processed.</small>
                </label>
              )}
            </section>
            </div>
            <div className="preflight-foot">
              <Button type="submit" variant="primary" disabled={!ready || starting}>{starting ? "Starting…" : "Start processing"}</Button>
              {error && <p role="alert" className="danger" style={{ marginTop: 10 }}>{error}</p>}
            </div>
          </aside>
        </form>
      </div>
    </main>
  );
}
