import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiBaseSync, downloadAsset, errorText, fetchJson, formatDateTime, formatDuration, type Job } from "../api";
import { toast } from "../components/Toast";
import Button from "../components/Button";
import GcpAlignmentWarning from "../components/GcpAlignmentWarning";
import ThreeViewer, { type MeasureResult, type ModelStats, type ModelLoadPhase, type ThreeViewerHandle } from "../components/ThreeViewer";
import { useProject } from "../hooks/useProject";
import { comparisonRows, comparisonSummary, type Comparison } from "../utils/comparison";
import { QUALITY } from "../utils/stages";

const LOADING: Partial<Record<ModelLoadPhase, string>> = {
  fetching: "Loading model",
  parsing: "Reading geometry",
  decoding: "Reading geometry",
  uploading: "Sending geometry to the graphics card",
};

/** What the model's scale rests on. Never stronger than the evidence stored with the job. */
function scaleStatement(job: Job): { short: string; text: string[] } {
  if (job.isGeoreferenced && job.georeferencing?.metricScaleStatus === "gcp_control") {
    const control = job.accuracy?.controlPoints;
    return {
      short: "Scale from ground control, not independently checked",
      text: [
        `Aligned to ${control?.count ?? "an unknown number of"} control points from ${job.gcp?.crsHeader ?? "the GCP file"}.`,
        `Fit to those points: ${control?.rms3D != null ? `${Number(control.rms3D).toFixed(3)} m RMS (3D)` : "not reported"}. This is not independent accuracy; no checkpoints were evaluated.`,
      ],
    };
  }
  if (job.isGeoreferenced) {
    return {
      short: "Approximate scale from drone GPS",
      text: [`Positioned with ${job.geotagged} frames that carry the drone’s own GPS.`, "Distances are approximate. Accuracy has not been checked against surveyed points."],
    };
  }
  return {
    short: "Relative scale",
    text: [job.geotagged > 0
      ? `${job.geotagged} frames carry GPS, but the engine did not produce a positioned model. Distances are in model units, not metres.`
      : "No GPS positions were used. Distances are in model units, not metres."],
  };
}

/** What a repeated run shares with the project it repeats. */
function RepeatCheck({ job }: { job: Job }) {
  const nav = useNavigate();
  const [result, setResult] = useState<Comparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    fetchJson<Comparison>(`/jobs/${job.reproduces}/compare/${job.id}`).then(setResult).catch((err) => setError(errorText(err)));
  }, [job.id, job.reproduces]);
  return (
    <section className="section">
      <h2>Compared with the original</h2>
      {error && <p className="muted">Could not compare. {error}</p>}
      {result && (
        <>
          <p className="muted" style={{ marginBottom: 8 }}>{comparisonSummary(result.same)}</p>
          <dl className="facts">
            {comparisonRows(result.same).map((row) => <div key={row.label} style={{ display: "contents" }}><dt>{row.label}</dt><dd>{row.value}</dd></div>)}
          </dl>
          <Button variant="ghost" onClick={() => nav(`/viewer/${job.reproduces}`)}>Open the original</Button>
        </>
      )}
    </section>
  );
}

export default function Viewer() {
  const { id } = useParams();
  const nav = useNavigate();
  const { job, error, refresh } = useProject(id);
  const [measuring, setMeasuring] = useState(false);
  const [layers, setLayers] = useState({ mesh: true, cloud: false, ortho: false });
  const [wireframe, setWireframe] = useState(false);
  const [coords, setCoords] = useState("—");
  const [measure, setMeasure] = useState<MeasureResult>(null);
  const [stats, setStats] = useState<ModelStats | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [phase, setPhase] = useState<ModelLoadPhase>("idle");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [inspector, setInspector] = useState(true);
  const viewer = useRef<ThreeViewerHandle>(null);

  const ready = phase === "loaded" && !loadError;
  const assetUrl = (asset: string) => `${apiBaseSync()}/jobs/${id}/assets/${asset}`;
  const onCoords = useCallback((text: string) => setCoords(text), []);
  const onMeasure = useCallback((result: MeasureResult) => setMeasure(result), []);

  useEffect(() => { if (!ready) setMeasuring(false); }, [ready]);

  const name = job?.name || "model";
  const unit = job?.isGeoreferenced ? "m" : "units";
  const scale = job ? scaleStatement(job) : null;
  const size = ready ? stats?.bbox?.size : undefined;
  const exports = [
    { label: "3D model", type: "GLB", file: "model.glb", name: `${name}.glb`, made: job?.hasModel },
    { label: "Point cloud", type: "LAZ", file: "model.laz", name: `${name}.laz`, made: job?.assets?.laz },
    { label: "Orthophoto", type: "GeoTIFF", file: "orthophoto.tif", name: `${name}_orthophoto.tif`, made: job?.assets?.orthophoto },
    { label: "Surface elevation", type: "DSM", file: "dsm.tif", name: `${name}_dsm.tif`, made: job?.assets?.dsm },
    { label: "Terrain elevation", type: "DTM", file: "dtm.tif", name: `${name}_dtm.tif`, made: job?.assets?.dtm },
    { label: "Quality report", type: "PDF", file: "report.pdf", name: `${name}_report.pdf`, made: job?.assets?.report },
    { label: "Project record", type: "JSON", file: "manifest.json", name: `${name}_manifest.json`, made: Boolean(job) },
  ];

  function save(asset: string, filename: string) {
    downloadAsset(id!, asset, filename)
      .then((saved) => saved && toast(`Saved ${filename}`))
      .catch((err) => toast(`Could not save ${filename}. ${errorText(err)}`, "err"));
  }

  async function repeat() {
    if (!window.confirm("Run this project again?\n\nposEye makes a new project from the same video, telemetry and settings, then compares the two. It takes about as long as the first run.")) return;
    try {
      const next = await fetchJson<Job>(`/jobs/${id}/reproduce`, { method: "POST" });
      nav(`/processing/${next.id}`);
    } catch (err) {
      toast(`Could not run it again. ${errorText(err)}`, "err");
    }
  }

  function saveView() {
    const image = viewer.current?.takeScreenshot();
    if (!image) return toast("Could not capture the view.", "err");
    const a = document.createElement("a");
    a.href = image;
    a.download = `${name}-view.png`;
    a.click();
  }

  const layerRow = (key: keyof typeof layers, label: string, available: boolean | undefined, note?: string) => (
    <label className="check">
      <input type="checkbox" checked={Boolean(available) && layers[key]} disabled={!available} onChange={(e) => setLayers({ ...layers, [key]: e.target.checked })} />
      <span className={available ? undefined : "muted"}>{label}<small>{available ? note : "Not generated for this project"}</small></span>
    </label>
  );

  return (
    <div className="viewer">
      <header className="viewer-bar">
        <Button variant="ghost" onClick={() => nav("/projects")}>
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10 3L5 8l5 5" /></svg>
          Projects
        </Button>
        <div className="viewer-title">
          <strong title={job?.name}>{job?.name || id}</strong>
          <span>{job?.hasModel && scale?.short}</span>
        </div>
        <div className="segmented" role="group" aria-label="Pointer tool">
          <button type="button" disabled={!ready} aria-pressed={!measuring} onClick={() => setMeasuring(false)}>Orbit</button>
          <button type="button" disabled={!ready} aria-pressed={measuring} onClick={() => setMeasuring(true)}>Measure</button>
        </div>
        <Button variant="ghost" disabled={!ready} onClick={() => viewer.current?.resetCamera()} title="Fit the model in view (R)">Fit</Button>
        <Button variant="ghost" disabled={!ready} aria-pressed={wireframe} onClick={() => setWireframe(!wireframe)}>Wireframe</Button>
        <Button variant="ghost" aria-pressed={inspector} onClick={() => setInspector(!inspector)}>Inspector</Button>
        <details
          className="menu"
          onKeyDown={(e) => {
            if (e.key !== "Escape" || !e.currentTarget.open) return;
            e.currentTarget.open = false;
            e.currentTarget.querySelector("summary")?.focus();
            e.stopPropagation();
          }}
          onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}
        >
          <summary className="btn btn-primary">Export</summary>
          <div className="menu-panel" tabIndex={-1}>
            {exports.map((e) => (
              <Button key={e.file} variant="ghost" disabled={!e.made} onClick={() => save(e.file, e.name)}>
                {e.label}<span className="muted small">{e.made ? e.type : "Not generated"}</span>
              </Button>
            ))}
            <hr />
            <Button variant="ghost" disabled={!ready} onClick={saveView}>Current view<span className="muted small">PNG</span></Button>
          </div>
        </details>
      </header>

      <div className="viewer-body">
        <div className="viewport">
          <ThreeViewer
            ref={viewer}
            modelUrl={id && job?.hasModel ? assetUrl("model.glb") : null}
            reloadKey={reloadKey}
            modelTransform={job?.georeferencing?.modelTransform ?? null}
            meshVisible={layers.mesh}
            cloudUrl={layers.cloud ? assetUrl("cloud.json") : null}
            cloudVisible={layers.cloud}
            measuring={measuring}
            wireframe={wireframe}
            showOrtho={layers.ortho}
            orthoUrl={layers.ortho ? assetUrl("orthophoto.jpg") : null}
            modelReady={ready}
            onCoords={onCoords}
            onMeasure={onMeasure}
            onStats={setStats}
            onLoadPhase={(next, detail) => {
              setPhase(next);
              setProgress(next === "fetching" ? detail?.progress ?? null : null);
              setLoadError(next === "failed" ? detail?.message || "The model could not be loaded." : null);
            }}
            onLoadError={setLoadError}
          />

          {job?.hasModel && !ready && !loadError && (
            <div className="float" role="status">
              {LOADING[phase] ?? "Preparing view"}
              <div className={`track${progress ? "" : " unknown"}`}><i style={progress ? { width: `${progress}%` } : undefined} /></div>
            </div>
          )}

          {loadError && (
            <div className="float" role="alert">
              <h2>The model could not be shown</h2>
              <p className="muted" style={{ margin: "4px 0 10px" }}>{loadError}</p>
              <Button onClick={() => { setLoadError(null); setReloadKey(reloadKey + 1); void refresh(); }}>Try again</Button>
              <p className="muted small" style={{ marginTop: 8 }}>You can still export the files.</p>
            </div>
          )}

          {(error && !job) || (job && !job.hasModel) ? (
            <div className="float">
              <h2>{job ? "This project has no 3D model" : "Could not open this project"}</h2>
              <p className="muted" style={{ margin: "4px 0 10px" }}>{job ? "Processing has not finished, or it stopped before the model was made." : error}</p>
              {job && <Button onClick={() => nav(`/processing/${id}`)}>View processing</Button>}
            </div>
          ) : null}

          {measuring && (
            <div className="float row" role="status">
              {!measure ? "Click the model to place the first point."
                : measure.distance === 0 ? "Click the next point."
                : <strong>{measure.distance.toFixed(2)} {job?.isGeoreferenced ? "m, approximate" : "model units"}</strong>}
              {measure && <Button variant="ghost" title="Clear points (Esc)" onClick={() => viewer.current?.clearMeasurements()}>Clear</Button>}
            </div>
          )}
        </div>

        {inspector && job && scale && (
          <aside className="inspector" aria-label="Inspector">
            <section className="section">
              <h2>Layers</h2>
              <div className="stack" style={{ gap: 8 }}>
                {layerRow("mesh", "3D model", job.hasModel)}
                {layerRow("cloud", "Points", job.assets?.laz, "A sample of the model’s surface, not the full LAZ cloud")}
                {layerRow("ortho", "Orthophoto", job.assets?.orthophoto, "Placed approximately under the model")}
              </div>
            </section>
            {job.hasModel && <section className="section">
              <h2>Scale and position</h2>
              <GcpAlignmentWarning job={job} />
              <div className="stack muted" style={{ gap: 6 }}>{scale.text.map((line) => <p key={line}>{line}</p>)}</div>
            </section>}
            {size && stats && (
              <section className="section">
                <h2>Model</h2>
                <dl className="facts">
                  <dt>Width</dt><dd>{size.x.toFixed(2)} {unit}</dd>
                  <dt>Depth</dt><dd>{size.z.toFixed(2)} {unit}</dd>
                  <dt>Height</dt><dd>{size.y.toFixed(2)} {unit}</dd>
                  <dt>Vertices</dt><dd>{stats.vertices.toLocaleString()}</dd>
                  <dt>Triangles</dt><dd>{stats.triangles.toLocaleString()}</dd>
                </dl>
              </section>
            )}
            <section className="section">
              <h2>Processing</h2>
              <dl className="facts">
                <dt>Frames used</dt><dd>{job.frameCount || "—"}</dd>
                <dt>Quality</dt><dd>{QUALITY[job.preset] ?? job.preset}</dd>
                <dt>Time taken</dt><dd>{formatDuration(job.durationSeconds || null)}</dd>
                <dt>Finished</dt><dd>{formatDateTime(job.completedAt)}</dd>
              </dl>
              {job.hasModel && <div style={{ marginTop: 10 }}><Button onClick={() => void repeat()}>Run again and compare</Button></div>}
            </section>
            {job.hasModel && job.reproduces && <RepeatCheck key={job.id} job={job} />}
          </aside>
        )}
      </div>

      <footer className="viewer-status">
        <span>{ready && (coords === "—" ? "Point at the model to read coordinates" : coords)}</span>
        <span>{ready && "Drag to orbit, right-drag to pan, scroll to zoom. R fits the model."}</span>
      </footer>
    </div>
  );
}
