import { Fragment, useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ApiError, apiBaseSync, downloadAsset, errorText, fetchJson, formatDateTime, formatDuration, type Job } from "../api";
import { toast } from "../components/Toast";
import Button from "../components/Button";
import CheckpointResult from "../components/CheckpointResult";
import GcpAlignmentWarning from "../components/GcpAlignmentWarning";
import ProfilePanel from "../components/ProfilePanel";
import Measurements from "../components/Measurements";
import ShareRecord from "../components/ShareRecord";
import { FEWEST, formatArea, formatLength, type Drawing, type Kind, type Measurement } from "../utils/measure";
import { INTERVALS, defaultInterval } from "../utils/profile";
import MapView, { type MapLayers, type MapPicture } from "../components/MapView";
import FlightReplay from "../components/FlightReplay";
import ThreeViewer, { type MeasureResult, type ModelStats, type ModelLoadPhase, type PointSelection, type ThreeViewerHandle } from "../components/ThreeViewer";
import { useProject } from "../hooks/useProject";
import { checkResult, shortStatement } from "../utils/checkpoints";
import { comparisonRows, comparisonSummary, type Comparison } from "../utils/comparison";
import { eligibilityRows, withheldReason, type Eligibility } from "../utils/eligibility";
import { viewerShortcut } from "../utils/shortcuts";
import { INSPECTOR_DEFAULT, INSPECTOR_MAX, INSPECTOR_MIN, clampInspectorWidth, widthAfterKey } from "../utils/inspector-width";
import RunningNotice from "../components/RunningNotice";
import { useRunningJobs } from "../hooks/useRunningJobs";
import { crsLabel, formatDirection, formatPixelSize, contourLayer, formatPosition, framePosition, heightStatement, modelShift, northStatement, stepFrame, viewTarget, type MapData, type PlaceHeights, type Selection, type XY } from "../utils/map";
import { QUALITY } from "../utils/stages";

const LOADING: Partial<Record<ModelLoadPhase, string>> = {
  fetching: "Loading model",
  parsing: "Reading geometry",
  decoding: "Reading geometry",
  uploading: "Sending geometry to the graphics card",
};

/** What the model's scale rests on. Never stronger than the evidence stored with the job. */
function scaleStatement(job: Job): { short: string; text: string[] } {
  const checked = checkResult(job)?.stats;
  if (job.isGeoreferenced && job.georeferencing?.metricScaleStatus === "gcp_control") {
    const control = job.accuracy?.controlPoints;
    return {
      short: checked ? `Scale from ground control, ${shortStatement(checked)}` : "Scale from ground control, not independently checked",
      text: [
        `Aligned to ${control?.count ?? "an unknown number of"} control points from ${job.gcp?.crsHeader ?? "the GCP file"}.`,
        `Fit to those points: ${control?.rms3D != null ? `${Number(control.rms3D).toFixed(3)} m RMS (3D)` : "not reported"}. This is not independent accuracy${checked ? "; the checkpoints below are" : "; no checkpoints were evaluated"}.`,
      ],
    };
  }
  if (job.isGeoreferenced) {
    return {
      short: checked ? `Approximate scale from drone GPS, ${shortStatement(checked)}` : "Approximate scale from drone GPS",
      text: [`Positioned with ${job.geotagged} frames that carry the drone’s own GPS.`, checked ? "Distances are approximate." : "Distances are approximate. Accuracy has not been checked against surveyed points."],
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
    let live = true; // a late answer for a previous job must not show under this one
    fetchJson<Comparison>(`/jobs/${job.reproduces}/compare/${job.id}`)
      .then((next) => { if (live) setResult(next); })
      .catch((err) => { if (live) setError(errorText(err)); });
    return () => { live = false; };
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

/** The engine's heights at a selected place, as stored in its files. */
function HeightFacts({ jobId, at, reference }: { jobId: string; at: XY; reference?: string }) {
  const [found, setFound] = useState<PlaceHeights | "failed" | null>(null);
  const [x, y] = at;
  useEffect(() => {
    let current = true;
    setFound(null);
    fetchJson<PlaceHeights>(`/jobs/${jobId}/map/heights?x=${x}&y=${y}`).then((h) => current && setFound(h)).catch(() => current && setFound("failed"));
    return () => { current = false; };
  }, [jobId, x, y]);
  if (!found) return null;
  if (found === "failed") return <><dt>Heights</dt><dd>Could not be read</dd></>;
  const dsm = found.dsm?.height, dtm = found.dtm?.height, slope = (found.dtm ?? found.dsm)?.slopeDeg;
  if (dsm == null && dtm == null) return <><dt>Heights</dt><dd>None here</dd></>;
  return (
    <>
      <dt>Height reference</dt><dd>{reference ?? "unknown"}</dd>
      {dsm != null && <><dt>Surface</dt><dd>{dsm.toFixed(2)} m</dd></>}
      {dtm != null && <><dt>Ground</dt><dd>{dtm.toFixed(2)} m</dd></>}
      {dsm != null && dtm != null && <><dt>Above ground</dt><dd>{(dsm - dtm).toFixed(2)} m</dd></>}
      {slope != null && <><dt>{found.dtm ? "Ground slope" : "Surface slope"}</dt><dd>{slope.toFixed(1)}°</dd></>}
    </>
  );
}

const NONE: Drawing[] = [];

type SelectionProps = { jobId: string; map: MapData; selected: Selection | null; onSelect: (selection: Selection | null) => void };

/** The frame or place selected on the map and in the 3D view. */
function SelectionSection({ jobId, map, selected, onSelect, hint, heightReference }: SelectionProps & { hint: string; heightReference?: string }) {
  const { crs, frames } = map;
  const name = selected && "frame" in selected ? selected.frame : null;
  const frame = frames.find((f) => f.name === name);
  const drawn = frames.some(framePosition);
  const placed = frames.filter((f) => f.solved).length;
  const step = (by: 1 | -1) => { const next = stepFrame(frames, name, by); if (next) onSelect({ frame: next }); };
  return (
    <section className="section">
      <h2>{selected && "at" in selected ? "Place" : "Frame"}</h2>
      <div className="row" style={{ marginBottom: 8 }}>
        <Button disabled={!drawn} onClick={() => step(-1)} title="Previous frame">Previous</Button>
        <Button disabled={!drawn} onClick={() => step(1)} title="Next frame">Next</Button>
        <Button variant="ghost" disabled={!selected} onClick={() => onSelect(null)}>Clear</Button>
      </div>
      <div aria-live="polite">
        {!selected && <p className="muted">{placed ? `${placed} of ${frames.length} frames were placed by the engine.` : "The engine reported no camera positions."} {hint}</p>}
        {selected && "at" in selected && (
          <dl className="facts">
            <dt>Position</dt><dd>{formatPosition(selected.at, crs.unit)}</dd>
            {(map.heights.dsm || map.heights.dtm) && <HeightFacts jobId={jobId} at={selected.at} reference={heightReference} />}
          </dl>
        )}
        {frame && (
          <dl className="facts">
            <dt>File</dt><dd>{frame.name}</dd>
            {frame.timeS != null && <><dt>Video time</dt><dd>{frame.timeS.toFixed(1)} s</dd></>}
            <dt>Camera</dt><dd>{frame.solved ? formatPosition(frame.solved, crs.unit) : "Not placed by the engine"}</dd>
            {frame.headingDeg != null && frame.pitchDeg != null && <><dt>Looks</dt><dd>{formatDirection(frame.headingDeg, frame.pitchDeg)}</dd></>}
            <dt>Drone GPS</dt><dd>{frame.gps ? formatPosition(frame.gps, crs.unit) : "None"}</dd>
            {frame.offsetM != null && <><dt>Apart</dt><dd>{frame.offsetM.toFixed(2)} m</dd></>}
          </dl>
        )}
      </div>
    </section>
  );
}

type MapInspectorProps = SelectionProps & { drawings: ReactNode; pictures: ReactNode; rows: ReactNode; control: boolean; checked: boolean; eligibility: Eligibility | null | undefined };

/** Where the inspector's width is set from the keyboard or by dragging. */
function InspectorHandle({ width, onChange }: { width: number; onChange: (next: number) => void }) {
  const drag = useRef<{ x: number; w: number } | null>(null);
  const stop = () => { drag.current = null; };
  return (
    <div
      className="inspector-handle"
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the inspector"
      aria-valuemin={INSPECTOR_MIN}
      aria-valuemax={INSPECTOR_MAX}
      aria-valuenow={width}
      tabIndex={0}
      onPointerDown={(e) => { drag.current = { x: e.clientX, w: width }; e.currentTarget.setPointerCapture(e.pointerId); }}
      onPointerMove={(e) => { if (drag.current) onChange(clampInspectorWidth(drag.current.w + (drag.current.x - e.clientX))); }}
      onPointerUp={stop}
      onPointerCancel={stop}
      onKeyDown={(e) => {
        const next = widthAfterKey(width, e.key);
        if (next !== null) { e.preventDefault(); onChange(next); }
      }}
    />
  );
}

function MeasurementStatus({ eligibility }: { eligibility: Eligibility | null | undefined }) {
  return (
    <section className="section" aria-labelledby="measure-status">
      <h2 id="measure-status">Measurement status</h2>
      {eligibility === undefined && <p className="muted small">Reading the quality report…</p>}
      {eligibility === null && <p className="muted small">The quality report could not be read, so measurement status is not known.</p>}
      {eligibility && (
        <>
          <dl className="facts">
            {eligibilityRows(eligibility).map((row) => (
              <Fragment key={row.kind}>
                <dt>{row.label}</dt>
                <dd className={row.tone ? `status-${row.tone}` : undefined}>{row.status}</dd>
              </Fragment>
            ))}
          </dl>
          <dl className="facts">
            <dt>Height reference</dt>
            <dd>{eligibility.heightReference ?? "unknown"}</dd>
          </dl>
          {eligibility.reasons.map((reason) => <p key={reason} className="muted small">{reason}</p>)}
          {eligibility.checkpointError?.outliers?.length ? (
            <dl className="facts">
              <dt>Far off the rest</dt>
              <dd>{eligibility.checkpointError.outliers.map((o) => `${o.id} (${o.error3DM.toFixed(2)} m)`).join(", ")}</dd>
            </dl>
          ) : null}
        </>
      )}
    </section>
  );
}

function MapInspector({ jobId, map, drawings, pictures, rows, selected, onSelect, control, checked, eligibility }: MapInspectorProps) {
  const { crs, orthophoto, offsets } = map;
  return (
    <aside className="inspector" aria-label="Inspector">
      <MeasurementStatus eligibility={eligibility} />
      {drawings}
      <section className="section">
        <h2>Picture</h2>
        <div className="stack" role="radiogroup" aria-label="Picture" style={{ gap: 8 }}>{pictures}</div>
      </section>
      <section className="section">
        <h2>Drawn on top</h2>
        <div className="stack" style={{ gap: 8 }}>{rows}</div>
      </section>
      <SelectionSection jobId={jobId} map={map} selected={selected} onSelect={onSelect} heightReference={eligibility?.heightReference} hint="Click one, or any place on the map. The 3D view goes there when you open it." />
      <section className="section">
        <h2>Coordinates</h2>
        <dl className="facts">
          <dt>System</dt><dd>{crs.name ?? "Unnamed"}</dd>
          {crs.epsg && <><dt>Code</dt><dd>EPSG:{crs.epsg}</dd></>}
          <dt>Unit</dt><dd>{crs.unit}</dd>
          {orthophoto && <><dt>Orthophoto pixel</dt><dd>{formatPixelSize(orthophoto.pixelWidth, crs.unit, crs.unitToMetre)}</dd></>}
        </dl>
        <div className="stack muted" style={{ gap: 6, marginTop: 8 }}>
          <p>{northStatement(crs.trueNorthDeg)}</p>
          {!crs.gpsDatum && <p>This system does not use the GPS datum. Drone GPS positions were converted without local correction grids and can be metres off here.</p>}
        </div>
      </section>
      <section className="section">
        <h2>How sure is this</h2>
        <div className="stack muted" style={{ gap: 6 }}>
          <p>{control ? "The orthophoto and cameras were placed with ground control points." : "Everything here is placed with the drone’s own GPS, which can be metres off."} {checked ? "The 3D view’s inspector shows the error measured at checkpoints." : control ? "Their accuracy was not checked independently." : "It has not been checked against surveyed points."}</p>
          {(map.heights.dsm || map.heights.dtm) && <p>{heightStatement(map.heights, control)}</p>}
          {(map.heights.dsm || map.heights.dtm) && <p>The engine fills gaps by itself, for example on water, and does not mark them. Smooth patches with straight edges are usually such places.</p>}
          {map.heights.dtm && <p>The engine decides by shape which points are ground, and fills in the ground below trees and buildings from what lies around them.</p>}
          {offsets && <p>Cameras lie {offsets.medianM.toFixed(2)} m from their GPS position in the middle case, {offsets.maxM.toFixed(2)} m at most. This compares two estimates and is not accuracy. One part of the flight far off the path can mean a bent model.</p>}
        </div>
      </section>
    </aside>
  );
}

/** Another project starts from nothing: no map, selection or model of the one before. */
export default function Viewer() {
  const { id } = useParams();
  return <ProjectViewer key={id} id={id!} />;
}

function ProjectViewer({ id }: { id: string }) {
  const navigate = useNavigate();
  const nav = useNavigate();
  const { job, error, refresh } = useProject(id);
  const [measuring, setMeasuring] = useState(false);
  const [layers, setLayers] = useState({ mesh: true, cloud: false, ortho: false });
  const [clip, setClip] = useState<{ low: number; high: number } | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [pointSel, setPointSel] = useState<PointSelection | null>(null);
  // Saved camera views, kept per project in this browser; they hold scene coordinates from one model load.
  type SavedView = { name: string; pos: [number, number, number]; target: [number, number, number] };
  const viewsKey = `posEye.views.${id}`;
  const [views, setViews] = useState<SavedView[]>([]);
  useEffect(() => {
    try { setViews(JSON.parse(localStorage.getItem(viewsKey) ?? "[]")); } catch { setViews([]); }
  }, [viewsKey]);
  const saveViews = (next: SavedView[]) => {
    setViews(next);
    try { localStorage.setItem(viewsKey, JSON.stringify(next)); } catch { /* storage full or off: the views last this session */ }
  };
  const [cloudProgress, setCloudProgress] = useState<{ shown: number; total: number } | null>(null);
  const [wireframe, setWireframe] = useState(false);
  const [coords, setCoords] = useState("—");
  const [measure, setMeasure] = useState<MeasureResult>(null);
  const [stats, setStats] = useState<ModelStats | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [phase, setPhase] = useState<ModelLoadPhase>("idle");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [inspector, setInspector] = useState(true);
  const running = useRunningJobs();
  const [view, setView] = useState<"3d" | "map">("3d");
  const [map, setMap] = useState<MapData | null>(null);
  const [eligibility, setEligibility] = useState<Eligibility | null | undefined>(undefined);
  const [inspectorWidth, setInspectorWidth] = useState(() => clampInspectorWidth(Number(localStorage.getItem("pose-inspector-width")) || INSPECTOR_DEFAULT));
  const [mapError, setMapError] = useState<string | null>(null);
  const [mapLayers, setMapLayers] = useState<MapLayers>({ picture: "ortho", slope: false, shaded: true, contours: false, interval: 1, track: true, frames: true, offsets: false, drawings: true });
  const [selection, setSelection] = useState<Selection | null>(null);
  const [shift, setShift] = useState<XY | null>(null); // from the model's coordinates to the map's
  const shown = useRef<Selection | null>(null); // the selection the 3D view already went to
  const [tool, setTool] = useState<Kind | null>(null); // the pointer draws this instead of selecting
  const [points, setPoints] = useState<XY[]>([]);
  const [items, setItems] = useState<Drawing[] | null>(null);
  const [itemsError, setItemsError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [found, setFound] = useState<{ of: XY[]; result?: Measurement; error?: string; withheld?: string } | null>(null);
  const saving = useRef(false);
  const [mark, setMark] = useState<XY | null>(null);
  const [mapFit, setMapFit] = useState(0);
  const [mapCoords, setMapCoords] = useState("—");
  const viewer = useRef<ThreeViewerHandle>(null);

  const ready = phase === "loaded" && !loadError;
  const assetUrl = (asset: string) => `${apiBaseSync()}/jobs/${id}/assets/${asset}`;
  const onCoords = useCallback((text: string) => setCoords(text), []);
  const onMeasure = useCallback((result: MeasureResult) => setMeasure(result), []);

  useEffect(() => { if (!ready) setMeasuring(false); }, [ready]);

  const onMap = view === "map";
  const wantsMap = onMap || Boolean(ready && job?.isGeoreferenced); // the 3D view needs the positions too
  useEffect(() => { localStorage.setItem("pose-inspector-width", String(inspectorWidth)); }, [inspectorWidth]);
  useEffect(() => {
    if (!job?.isGeoreferenced || eligibility !== undefined) return;
    let live = true;
    fetchJson<{ measurementEligibility?: Eligibility }>(`/jobs/${id}/quality`)
      .then((report) => { if (live) setEligibility(report.measurementEligibility ?? null); })
      .catch(() => { if (live) setEligibility(null); });
    return () => { live = false; };
  }, [id, onMap, job?.isGeoreferenced, eligibility]);
  useEffect(() => {
    if (!wantsMap || map || mapError) return;
    fetchJson<MapData>(`/jobs/${id}/map`).then((data) => {
      setMap((had) => had ?? data);
      setMapLayers((had) => ({ ...had, picture: !data.orthophoto && had.picture === "ortho" ? "none" : had.picture, interval: defaultInterval(data.heights.low, data.heights.high) }));
    }).catch((err) => setMapError(errorText(err)));
  }, [id, wantsMap, map, mapError]);

  useEffect(() => {
    const centre = ready && map ? viewer.current?.modelCentre() : null;
    shown.current = null; // a reloaded model starts with the whole of it in view
    setShift(centre ? modelShift(map!, centre) : null);
  }, [ready, map]);

  // Going to the 3D view moves it only when something else was selected since, so looking at the map does not lose the view.
  useEffect(() => {
    if (onMap || !shift || !map || selection === shown.current) return;
    shown.current = selection;
    const target = selection && viewTarget(map.frames, selection);
    viewer.current?.clearMark();
    if (target && !viewer.current?.show(target)) toast("The 3D model does not reach this place.", "err");
  }, [onMap, shift, map, selection]);

  useEffect(() => {
    if (!map || items || itemsError) return;
    let live = true;
    fetchJson<Drawing[]>(`/jobs/${id}/map/annotations`)
      .then((next) => { if (live) setItems(next); })
      .catch((err) => { if (live) setItemsError(errorText(err)); });
    return () => { live = false; };
  }, [id, map, items, itemsError]);

  const open = items?.find((item) => item.id === openId) ?? null;
  // What is being drawn, else the open line, whose profile is not kept.
  const kind = tool ?? (open?.type === "line" ? "line" : null);
  const shape = tool ? points : open?.type === "line" ? open.points : null;
  useEffect(() => {
    if (!onMap || !kind || kind === "note" || !shape || shape.length < FEWEST[kind]) return;
    const need = kind === "line" ? "distance" : "area";
    // A number the report withholds is not asked for, so none can come back.
    if (eligibility?.measurements?.[need] === "invalid") { setFound({ of: shape, withheld: withheldReason(eligibility, need) }); return; }
    let current = true;
    fetchJson<Measurement>(`/jobs/${id}/map/measure`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ type: kind, points: shape }) })
      .then((result) => current && setFound({ of: shape, result }))
      .catch((err) => current && setFound(err instanceof ApiError && err.status === 409 ? { of: shape, withheld: withheldReason(eligibility, need) } : { of: shape, error: errorText(err) }));
    return () => { current = false; };
  }, [id, onMap, kind, shape, eligibility]);
  const measured = found?.of === shape ? found : null;

  const choose = useCallback((next: Kind | null) => { setTool(next); setPoints([]); if (next) setOpenId(null); }, []);
  const keep = useCallback((type: Kind, at: XY[]) => {
    if (saving.current) return;
    saving.current = true;
    fetchJson<Drawing>(`/jobs/${id}/map/annotations`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ type, points: at }) })
      .then((item) => { setItems((had) => [...(had ?? []), item]); choose(null); setOpenId(item.id); setInspector(true); })
      .catch((err) => toast(`Could not keep this ${type}. ${errorText(err)}`, "err"))
      .finally(() => { saving.current = false; });
  }, [id, choose]);
  const onPoint = useCallback((at: XY) => {
    if (tool === "note") keep("note", [at]);
    else setPoints((had) => (had.length && had[had.length - 1][0] === at[0] && had[had.length - 1][1] === at[1] ? had : [...had, at]));
  }, [tool, keep]);
  const finish = useCallback(() => { if (tool && points.length >= FEWEST[tool]) keep(tool, points); }, [tool, points, keep]);
  useEffect(() => {
    const onShortcut = (e: KeyboardEvent) => {
      const on = e.target instanceof Element ? e.target : document.body;
      const action = viewerShortcut(e.key, { typing: Boolean(on.closest("input, textarea, select")), modifier: e.ctrlKey || e.metaKey || e.altKey, georeferenced: Boolean(job?.isGeoreferenced) });
      if (action === "inspector") setInspector((v) => !v);
      else if (action === "map") setView(onMap ? "3d" : "map");
    };
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, [job?.isGeoreferenced, onMap]);
  useEffect(() => {
    if (!onMap || !tool) return;
    const onKey = (e: KeyboardEvent) => {
      const on = e.target instanceof Element ? e.target : document.body;
      if (e.key === "Escape") { if (points.length) setPoints([]); else choose(null); }
      else if (on.closest("input, textarea, select")) return;
      else if (e.key === "Backspace") setPoints((had) => had.slice(0, -1));
      else if (e.key === "Enter" && !on.closest("button, summary, a")) finish();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onMap, tool, points, finish, choose]);

  // Keeps the same points, so that a new name does not read the profile again.
  const onItem = useCallback((item: Drawing) => setItems((had) => had && had.map((old) => (old.id === item.id ? { ...item, points: old.points } : old))), []);
  async function deleteItem(item: Drawing) {
    if (!window.confirm(`Delete “${item.name}”?\n\nThis cannot be undone.`)) return;
    try {
      await fetchJson(`/jobs/${id}/map/annotations/${item.id}`, { method: "DELETE" });
      setItems((had) => had && had.filter((old) => old.id !== item.id));
      setOpenId(null);
    } catch (err) {
      toast(`Could not delete “${item.name}”. ${errorText(err)}`, "err");
    }
  }

  const onPick = useCallback((at: XY, height: number) => setSelection({ at, height }), []);

  const hasHeights = Boolean(map?.heights.dsm || map?.heights.dtm);
  const onHeights = mapLayers.picture === "dsm" || mapLayers.picture === "dtm";
  const name = job?.name || "model";
  const unit = job?.isGeoreferenced ? "m" : "units";
  const scale = job ? scaleStatement(job) : null;
  const size = ready ? stats?.bbox?.size : undefined;
  const exports = [
    { label: "3D model", type: "GLB", file: "model.glb", name: `${name}.glb`, made: job?.hasModel },
    { label: "Point cloud", type: "LAZ", file: "model.laz", name: `${name}.laz`, made: job?.assets?.laz },
    { label: "Orthophoto", type: "GeoTIFF", file: "orthophoto.tif", name: `${name}_orthophoto.tif`, made: job?.assets?.orthophoto },
    { label: "Surface elevation", type: "DSM", file: "dsm.tif", name: `${name}_dsm.tif`, made: job?.assets?.dsm, missing: "Made at Balanced quality and above." },
    { label: "Terrain elevation", type: "DTM", file: "dtm.tif", name: `${name}_dtm.tif`, made: job?.assets?.dtm, missing: "Made at High quality and above." },
    { label: "Quality report", type: "PDF", file: "report.pdf", name: `${name}_report.pdf`, made: job?.assets?.report, missing: job?.preset === "low" ? "Fast skips the quality report. Make the project at Balanced or above to get one." : "This project has no quality report." },
    { label: "Quality summary", type: "HTML", file: "quality-report.html", name: `${name}_quality.html`, made: job?.hasModel },
    { label: "Project record", type: "JSON", file: "manifest.json", name: `${name}_manifest.json`, made: Boolean(job),
      note: "Full copy for reproducing or backing up. It contains the location, file names and times of this project. To pass it on to others, use the shared record below." },
  ];

  function save(asset: string, filename: string) {
    downloadAsset(id, asset, filename)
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

  const [retrying, setRetrying] = useState(false);
  async function retryHeights() {
    if (retrying) return;
    const minutes = Math.max(1, Math.round((job?.durationSeconds ?? 0) / 60));
    if (!window.confirm(`The camera heights disagree with GPS altitude, so the model may be shifted over the site.\n\nRun this project again with the engine's GPS accuracy set to 1 m? It takes about ${minutes} minutes and uses disk space while it runs.\n\nThe original project is kept as it is. Agreement with GPS does not prove the model is accurate.`)) return;
    setRetrying(true);
    try {
      const next = await fetchJson<Job>(`/jobs/${id}/retry-heights`, { method: "POST" });
      nav(`/processing/${next.id}`);
    } catch (err) {
      setRetrying(false);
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

  const checkRow = (label: string, on: boolean, set: (on: boolean) => void, available: boolean | undefined, note?: string, missing = "Not generated for this project") => (
    <label className="check">
      <input type="checkbox" checked={Boolean(available) && on} disabled={!available} onChange={(e) => set(e.target.checked)} />
      <span className={available ? undefined : "muted"}>{label}<small>{available ? note : missing}</small></span>
    </label>
  );
  const layerRow = (key: keyof typeof layers, label: string, available: boolean | undefined, note?: string) =>
    checkRow(label, layers[key], (on) => setLayers({ ...layers, [key]: on }), available, note);
  const pictureRow = (picture: MapPicture, label: string, available: boolean, note?: string, missing?: string) => (
    <label className="check">
      <input type="radio" name="picture" checked={mapLayers.picture === picture} disabled={!available} onChange={() => setMapLayers({ ...mapLayers, picture })} />
      <span className={available ? undefined : "muted"}>{label}<small>{available ? note : missing}</small></span>
    </label>
  );
  const mapRow = (key: "drawings" | "slope" | "shaded" | "contours" | "track" | "frames" | "offsets", label: string, available: boolean, note: string, missing?: string) =>
    checkRow(label, mapLayers[key], (on) => setMapLayers({ ...mapLayers, [key]: on }), available, note, missing);

  return (
    <div className="viewer" style={{ "--inspector-w": `${inspectorWidth}px` } as CSSProperties}>
      <header className="viewer-bar">
        <Button variant="ghost" onClick={() => nav("/projects")}>
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10 3L5 8l5 5" /></svg>
          Projects
        </Button>
        <div className="viewer-title">
          <h1 className="viewer-name" title={job?.name}>{job?.name || id}</h1>
          <span>{[job?.hasModel && scale?.short, onMap && map && crsLabel(map.crs)].filter(Boolean).join(" · ")}</span>
        </div>
        <div className="segmented" role="group" aria-label="View">
          <button type="button" aria-pressed={!onMap} onClick={() => setView("3d")}>3D</button>
          <button type="button" disabled={!job?.isGeoreferenced} title={job && !job.isGeoreferenced ? "This project has no position on Earth" : undefined} aria-pressed={onMap} onClick={() => setView("map")}>Map</button>
        </div>
        <RunningNotice jobs={running} />
        {job?.isGeoreferenced && <Button variant="ghost" onClick={() => navigate(`/compare/${id}`)}>Compare</Button>}
        {!onMap && <div className="segmented" role="group" aria-label="Pointer tool">
          <button type="button" disabled={!ready} aria-pressed={!measuring} onClick={() => setMeasuring(false)}>Orbit</button>
          <button type="button" disabled={!ready} aria-pressed={measuring} onClick={() => setMeasuring(true)}>Measure</button>
        </div>}
        {onMap && <div className="segmented" role="group" aria-label="Pointer tool">
          {([[null, "Select"], ["note", "Note"], ["line", "Line"], ["area", "Area"]] as const).map(([key, label]) => (
            <button key={label} type="button" disabled={!items && key !== null} aria-pressed={tool === key} onClick={() => choose(key)}>{label}</button>
          ))}
        </div>}
        {onMap
          ? <Button variant="ghost" disabled={!map} onClick={() => setMapFit(mapFit + 1)} title="Fit the whole flight in view">Fit</Button>
          : <Button variant="ghost" disabled={!ready} onClick={() => viewer.current?.resetCamera()} title="Fit the model in view (R)">Fit</Button>}
        {!onMap && <Button variant="ghost" disabled={!ready} aria-pressed={wireframe} onClick={() => setWireframe(!wireframe)}>Wireframe</Button>}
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
              <Fragment key={e.file}>
                <Button variant="ghost" disabled={!e.made} onClick={() => save(e.file, e.name)}>
                  {e.label}<span className="muted small">{e.made ? e.type : "Not generated"}</span>
                </Button>
                {!e.made && e.missing && <p className="muted small" style={{ padding: "0 12px 8px", maxWidth: 320 }}>{e.missing}</p>}
                {"note" in e && e.note && <p className="muted small" style={{ padding: "0 12px 8px", maxWidth: 320 }}>{e.note}</p>}
              </Fragment>
            ))}
            <hr />
            <Button variant="ghost" disabled={!ready} onClick={saveView}>Current 3D view<span className="muted small">PNG</span></Button>
            {job?.stage === "ready" && (
              <>
                <hr />
                <ShareRecord jobId={id} name={name} />
              </>
            )}
          </div>
        </details>
      </header>

      <div className="viewer-body">
        {onMap && (
          <div className="map-column">
            <div className="viewport">
              {map && <MapView jobId={id} data={map} layers={mapLayers} selected={selection} fitKey={mapFit} items={items ?? NONE} open={open} tool={tool} points={points} mark={mark}
                onSelect={setSelection} onPoint={onPoint} onFinish={finish} onOpen={setOpenId} onCoords={setMapCoords} />}
              {tool && map && (
                <div className="float row" role="status">
                  {tool === "note" ? "Click where the note goes."
                    : !points.length ? `Click the first ${tool === "line" ? "point" : "corner"}.`
                    : points.length < FEWEST[tool] ? `Click the next ${tool === "line" ? "point" : "corner"}.`
                    : measured?.withheld ? <><strong>Withheld.</strong> {measured.withheld}</>
                    : measured?.error ?? <strong>{measured?.result ? (tool === "line" ? formatLength(measured.result.measured.lengthM!) : formatArea(measured.result.measured.areaM2!)) : "Measuring"}</strong>}
                  {tool !== "note" && points.length >= FEWEST[tool] && <Button variant="primary" disabled={Boolean(measured?.error)} title="Keep it with the project (Enter or double-click)" onClick={finish}>Done</Button>}
                  {points.length > 0 && <Button variant="ghost" title="Remove the last point (Backspace)" onClick={() => setPoints(points.slice(0, -1))}>Undo</Button>}
                  <Button variant="ghost" title="Stop drawing (Esc)" onClick={() => choose(null)}>Cancel</Button>
                </div>
              )}
              {!map && !mapError && <div className="float" role="status">Reading positions<div className="track unknown"><i /></div></div>}
              {mapError && (
                <div className="float" role="alert">
                  <h2>The map could not be shown</h2>
                  <p className="muted" style={{ margin: "4px 0 10px" }}>{mapError}</p>
                  <Button onClick={() => setMapError(null)}>Try again</Button>
                </div>
              )}
            </div>
            {onMap && id && <FlightReplay jobId={id} onSelect={setSelection} />}
            {kind === "line" && shape && map && hasHeights && !measured?.withheld && <ProfilePanel name={open ? `${name}-${open.name}` : name} epsg={map.crs.epsg} line={shape} profile={measured?.result?.profile ?? null} error={measured?.error} onHover={setMark} />}
          </div>
        )}
        {/* Stays loaded behind the map: reading a large model again takes long. */}
        <div className="viewport" hidden={onMap}>
          <ThreeViewer
            ref={viewer}
            modelUrl={id && job?.hasModel ? assetUrl("model.glb") : null}
            reloadKey={reloadKey}
            modelTransform={job?.georeferencing?.modelTransform ?? null}
            meshVisible={layers.mesh}
            clip={clip}
            selectMode={selecting}
            onSelection={setPointSel}
            cloudUrl={layers.cloud && !job?.assets?.laz ? assetUrl("cloud.json") : null}
            cloudStreamUrl={layers.cloud && job?.assets?.laz && id ? `${apiBaseSync()}/jobs/${id}/cloud` : null}
            onCloudProgress={(shown, total) => setCloudProgress({ shown, total })}
            cloudVisible={layers.cloud}
            measuring={measuring}
            wireframe={wireframe}
            showOrtho={layers.ortho}
            orthoUrl={layers.ortho ? assetUrl("orthophoto.jpg") : null}
            modelReady={ready}
            shift={shift}
            unit={map?.crs.unit}
            onPick={onPick}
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

          {!onMap && id && <div className="replay-dock"><FlightReplay jobId={id} onSelect={setSelection} open /></div>}
          {measuring && (
            <div className="float row" role="status">
              {!measure ? "Click the model to place the first point."
                : job?.isGeoreferenced && eligibility === undefined ? "Reading the quality report…"
                : job?.isGeoreferenced && (eligibility === null || eligibility?.measurements?.distance === "invalid") ? <><strong>Withheld.</strong> {withheldReason(eligibility, "distance")}</>
                : measure.distance === 0 ? "Click the next point."
                : <strong>{measure.distance.toFixed(2)} {job?.isGeoreferenced ? "m, approximate" : "model units"}</strong>}
              {measure && <Button variant="ghost" title="Clear points (Esc)" onClick={() => viewer.current?.clearMeasurements()}>Clear</Button>}
            </div>
          )}
        </div>

        {inspector && (onMap ? Boolean(map) : Boolean(job && scale)) && <InspectorHandle width={inspectorWidth} onChange={setInspectorWidth} />}
        {inspector && onMap && map && (
          <MapInspector jobId={id} map={map} drawings={
            <Measurements jobId={id} items={items} error={itemsError} openId={openId} basis={scale?.short} onRetry={() => setItemsError(null)} onOpen={(next) => { choose(null); setOpenId(next); }}
              onChange={onItem} onDelete={(item) => void deleteItem(item)} onExport={(ext) => save(`measurements.${ext}`, `${name}_measurements.${ext}`)} eligibility={eligibility} />
          } pictures={
            <>
              {pictureRow("ortho", "Orthophoto", Boolean(map.orthophoto), "Made from the frames by the engine", map.orthophotoProblem ?? undefined)}
              {pictureRow("dsm", "Surface heights", Boolean(map.heights.dsm), "DSM: the highest points, with trees and buildings", map.heights.problems.dsm ?? "Made at Balanced quality and above")}
              {pictureRow("dtm", "Ground heights", Boolean(map.heights.dtm), "DTM: the ground alone, as the engine estimates it", map.heights.problems.dtm ?? "Made at High quality and above")}
              {pictureRow("none", "No picture", true)}
              {hasHeights && mapRow("slope", "Colour by slope", onHeights, `Steepness in degrees, from the average height of squares ${map.heights.smoothM} m wide`, "Choose surface or ground heights first")}
              {hasHeights && mapRow("shaded", "Shade the heights", onHeights && !mapLayers.slope, "Light from the north-west. Level ground keeps the colour of the legend", onHeights ? "Not used with slope" : "Choose surface or ground heights first")}
            </>
          } rows={
            <>
              {mapRow("drawings", "Notes and measurements", Boolean(items?.length), "Everything drawn on this map", "Nothing has been drawn yet")}
              {mapRow("contours", "Contour lines", hasHeights, `Of the ${contourLayer(map.heights, mapLayers.picture) === "dtm" ? "ground" : "surface"} heights. Every fifth line is thicker`, "Needs surface or ground heights")}
              {hasHeights && mapLayers.contours && (
                <label className="row indent">
                  One line every
                  <select value={mapLayers.interval} onChange={(e) => setMapLayers({ ...mapLayers, interval: Number(e.target.value) })}>
                    {INTERVALS.map((i) => <option key={i} value={i}>{i} m</option>)}
                  </select>
                </label>
              )}
              {mapRow("track", "Flight path", map.track.length > 0, "From the drone’s telemetry file", "The telemetry file is no longer there, or has no positions")}
              {mapRow("frames", "Frames used", map.frames.some(framePosition), "White: placed by the engine. Dashed: not placed, shown at its GPS position", "No frame has a position")}
              {mapRow("offsets", "GPS to camera", Boolean(map.offsets), "A line from each frame’s GPS position to where the engine placed it", "Needs both positions")}
            </>
          } selected={selection} onSelect={setSelection} control={job?.georeferencing?.metricScaleStatus === "gcp_control"} checked={Boolean(job && checkResult(job)?.stats)} eligibility={eligibility} />
        )}
        {inspector && !onMap && job && scale && (
          <aside className="inspector" aria-label="Inspector">
            <MeasurementStatus eligibility={eligibility} />
            <section className="section">
              <h2>Layers</h2>
              <div className="stack" style={{ gap: 8 }}>
                {layerRow("mesh", "3D model", job.hasModel)}
                {layerRow(
                  "cloud",
                  "Points",
                  job.assets?.laz,
                  cloudProgress ? `Showing ${cloudProgress.shown.toLocaleString()} of ${cloudProgress.total.toLocaleString()} points` : "Streams the full LAZ cloud by area"
                )}
                {layerRow("ortho", "Orthophoto", job.assets?.orthophoto, "Placed approximately under the model")}
              </div>
              {size && job.hasModel && (
                <div className="stack" style={{ gap: 8, marginTop: 12 }}>
                  <label className="check">
                    <input type="checkbox" checked={Boolean(clip)} onChange={(e) => setClip(e.target.checked ? { low: 0, high: size.y } : null)} />
                    <span>Clip heights<small>Hides the model and the points outside a height band</small></span>
                  </label>
                  {clip && (
                    <>
                      <label style={{ display: "grid", gap: 4 }}>
                        <span>Lowest: {clip.low.toFixed(1)} {unit}</span>
                        <input type="range" min={0} max={size.y} step={size.y / 200} value={clip.low} onChange={(e) => setClip({ ...clip, low: Math.min(Number(e.target.value), clip.high) })} />
                      </label>
                      <label style={{ display: "grid", gap: 4 }}>
                        <span>Highest: {clip.high.toFixed(1)} {unit}</span>
                        <input type="range" min={0} max={size.y} step={size.y / 200} value={clip.high} onChange={(e) => setClip({ ...clip, high: Math.max(Number(e.target.value), clip.low) })} />
                      </label>
                    </>
                  )}
                </div>
              )}
              {job.hasModel && layers.cloud && (
                <div className="stack" style={{ gap: 8, marginTop: 12 }}>
                  <Button variant={selecting ? "primary" : "ghost"} aria-pressed={selecting} onClick={() => { setSelecting(!selecting); setPointSel(null); }}>
                    {selecting ? "Stop selecting" : "Select points"}
                  </Button>
                  {selecting && <p className="muted">Drag a box over the points. Clipped points are not selected.</p>}
                  {pointSel && (
                    <p>
                      {pointSel.count === 0
                        ? "No points in that box."
                        : `${pointSel.count.toLocaleString()} points, ${pointSel.size.x.toFixed(1)} by ${pointSel.size.z.toFixed(1)} ${unit} across, ${pointSel.heights.low.toFixed(1)} to ${pointSel.heights.high.toFixed(1)} ${unit} above the model base.`}
                      {" "}<Button variant="ghost" onClick={() => setPointSel(null)}>Clear selection</Button>
                    </p>
                  )}
                </div>
              )}
              {job.hasModel && (
                <div className="stack" style={{ gap: 8, marginTop: 12 }}>
                  <Button onClick={() => {
                    const view = viewer.current?.getView();
                    if (view) saveViews([...views, { name: `View ${views.length + 1}`, pos: view.pos, target: view.target }]);
                  }}>Save this view</Button>
                  {views.map((v, i) => (
                    <div key={`${v.name}-${i}`} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                      <Button variant="ghost" onClick={() => viewer.current?.setView(v)}>{v.name}</Button>
                      <Button variant="ghost" onClick={() => saveViews(views.filter((_, j) => j !== i))} aria-label={`Remove ${v.name}`}>Remove</Button>
                    </div>
                  ))}
                </div>
              )}
            </section>
            {shift && map && <SelectionSection jobId={id} map={map} selected={selection} onSelect={setSelection} heightReference={eligibility?.heightReference} hint="Step through them to look from each camera, or double-click the model to go to a place. The map shows the same one." />}
            {job.hasModel && <section className="section">
              <h2>Scale and position</h2>
              <GcpAlignmentWarning job={job} />
              <div className="stack muted" style={{ gap: 6 }}>{scale.text.map((line) => <p key={line}>{line}</p>)}</div>
            </section>}
            <CheckpointResult job={job} />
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
              {job.heightRetryAvailable && <div role="status" style={{ marginTop: 10 }}><p>The camera heights disagree with GPS altitude. The model may be shifted over the site, and its measurements are withheld until this is resolved.</p><Button disabled={retrying} onClick={() => void retryHeights()}>{retrying ? "Starting the retry…" : "Try again with GPS accuracy 1 m"}</Button></div>}
            </section>
            {job.hasModel && job.reproduces && <RepeatCheck key={job.id} job={job} />}
          </aside>
        )}
      </div>

      <footer className="viewer-status">
        {onMap ? (
          <>
            <span>{map && (mapCoords === "—" ? "Point at the map to read coordinates" : mapCoords)}</span>
            <span>{map && (tool && tool !== "note" ? "Drag to move, scroll to zoom. Enter or double-click finishes, Backspace removes the last point, Esc cancels." : "Drag to move, scroll to zoom, click a frame or a place to select it.")}</span>
          </>
        ) : (
          <>
            <span>{ready && (coords === "—" ? "Point at the model to read coordinates" : coords)}</span>
            <span>{ready && `Drag to orbit, right-drag to pan, scroll to zoom. ${shift ? "Double-click goes to a place. " : ""}R fits the model. I shows or hides the inspector.`}</span>
          </>
        )}
      </footer>
    </div>
  );
}
