import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ChangeEvent, MouseEvent } from "react";
import { apiFetch, errorText, fetchJson } from "../api";
import Button from "./Button";
import {
  addPoint, boxToImage, deletePoint, DraftSaver, emptyDraft, framesPerPoint, imageToBox, importPoints, placeObservation, pointIdErrors,
  removeObservation, setCrs, setRole, updatePoint, type ExportSession, type Role, type TagDraft,
} from "../utils/gcpTagger";

type Frame = { name: string; width: number; height: number };

const ZOOMS = [1, 2, 4];

type Props = { jobId: string; frames: Frame[]; session: ExportSession };

/** In-app tagging of surveyed points on the job's staged frames. Export only: it writes the point files and submits nothing. */
export default function GcpTagger(props: Props) {
  const [saved, setSaved] = useState<{ draft: TagDraft; note: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    fetchJson<{ draft: Omit<TagDraft, "revision"> | null; note: string | null }>(`/jobs/${props.jobId}/gcp/draft`)
      // The revision goes on from the session's, so an export from before the tagger was closed is never taken for this one.
      .then(({ draft, note }) => live && setSaved({ draft: { ...emptyDraft(), ...draft, revision: props.session.revision }, note }))
      .catch((e) => live && setError(errorText(e)));
    return () => { live = false; };
  }, [props.jobId, props.session]);
  if (error) return <p role="alert" className="danger" style={{ marginTop: 12 }}>The saved marks could not be opened. {error}</p>;
  return saved ? <Tagger {...props} {...saved} /> : <p className="muted" style={{ marginTop: 12 }}>Opening the saved marks…</p>;
}

function Tagger({ jobId, frames, session, draft: saved, note }: Props & { draft: TagDraft; note: string | null }) {
  const [draft, setDraftState] = useState<TagDraft>(saved);
  const [, rerender] = useState(0);
  const [saver] = useState(() => new DraftSaver(({ revision: _, ...body }) => fetchJson(`/jobs/${jobId}/gcp/draft`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  }), () => rerender((n) => n + 1)));
  const [importErrors, setImportErrors] = useState<string[]>([]);
  // Selection, marks and deletion all use the point's internal key, so editing its ID never moves its marks.
  const [selected, setSelected] = useState<string | null>(draft.points[0]?.key ?? null);
  const [frameIdx, setFrameIdx] = useState(0);
  const [zoom, setZoom] = useState(1);
  // The blob URL is kept with its frame name, so a click can never land on one frame while another is shown.
  const [loaded, setLoaded] = useState<{ name: string; url: string } | null>(null);
  const [imgError, setImgError] = useState<string | null>(null);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const imgRef = useRef<HTMLImageElement>(null);
  const frame = frames[frameIdx];
  const src = loaded && loaded.name === frame?.name ? loaded.url : null;

  useEffect(() => () => void saver.flush(), [saver]);

  function setDraft(next: TagDraft) {
    setDraftState(next);
    saver.edit(next);
    session.draftChanged(next.revision);
  }

  async function importFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // so the same file can be chosen again after a correction
    if (!file) return;
    const { draft: next, errors: problems } = importPoints(draft, await file.text(), frames.map((f) => f.name), /check/i.test(file.name) ? "checkpoint" : "control");
    setImportErrors(problems);
    if (problems.length) return;
    setDraft(next);
    setSelected(selected ?? next.points[0].key);
  }

  useEffect(() => {
    if (!frame) return;
    let url: string | null = null;
    let live = true;
    setLoaded(null);
    setImgError(null);
    apiFetch(`/jobs/${encodeURIComponent(jobId)}/frames/${encodeURIComponent(frame.name)}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        if (!live) return;
        url = URL.createObjectURL(blob);
        setLoaded({ name: frame.name, url });
      })
      .catch((e) => live && setImgError(`Could not load ${frame.name}: ${e.message ?? e}`));
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [jobId, frame?.name]);

  useLayoutEffect(() => {
    const el = imgRef.current;
    if (!el) return;
    const measure = () => setBox({ w: el.clientWidth, h: el.clientHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [src, zoom]);

  function onImageLoad() {
    const el = imgRef.current;
    if (el && frame && (el.naturalWidth !== frame.width || el.naturalHeight !== frame.height)) {
      setImgError(`${frame.name} decoded as ${el.naturalWidth}x${el.naturalHeight}, but the manifest says ${frame.width}x${frame.height}. Marking is disabled for this frame.`);
    }
  }

  function onImageClick(e: MouseEvent<HTMLImageElement>) {
    if (!selected || !frame || imgError) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const hit = boxToImage(e.clientX - rect.left, e.clientY - rect.top, frame.width, frame.height, rect.width, rect.height);
    if (hit) setDraft(placeObservation(draft, selected, frame.name, hit.px, hit.py));
  }

  const counts = framesPerPoint(draft.observations);
  const onFrame = frame ? draft.observations.filter((o) => o.frame === frame.name) : [];
  const selectedPoint = draft.points.find((p) => p.key === selected);
  const selectedName = selectedPoint?.id.trim() || "point";
  const selectedOnFrame = onFrame.find((o) => o.pointKey === selected);
  const markedFrames = new Set(draft.observations.map((o) => o.frame));
  const idErrors = pointIdErrors(draft.points);
  const result = session.result;
  const errors = [...session.errors, ...(result?.errors ?? [])];

  return (
    <div style={{ marginTop: 12 }}>
      {note && <p role="alert" className="notice is-warn" style={{ marginBottom: 12 }}>{note}</p>}
      {saver.error && <p role="alert" className="notice is-danger" style={{ marginBottom: 12 }}>The marks could not be saved. They are lost if you close posEye now. {saver.error}</p>}

      <label className="field" style={{ marginBottom: 12, maxWidth: 420 }}>
        Coordinate system of the survey
        <input type="text" value={draft.crsHeader} placeholder="EPSG:32633 or WGS84 UTM 33N or +proj=…"
          onChange={(e) => setDraft(setCrs(draft, e.target.value))} />
      </label>

      <table className="points" style={{ marginBottom: 8 }}>
        <thead><tr><th></th><th>Point ID</th><th>Use as</th><th>X</th><th>Y</th><th>Z</th><th>Frames</th><th></th></tr></thead>
        <tbody>
          {draft.points.map((p, i) => {
            const label = p.id.trim() || `row ${i + 1}`;
            return (
              <tr key={p.key} className={p.key === selected ? "selected" : undefined}>
                <td><input type="radio" name={`gcp-point-${jobId}`} checked={p.key === selected} onChange={() => setSelected(p.key)} aria-label={`Select ${label} for marking`} /></td>
                <td><input type="text" value={p.id} size={8} onChange={(e) => setDraft(updatePoint(draft, p.key, "id", e.target.value))} aria-label={`Point ID, row ${i + 1}`} /></td>
                <td>
                  <select value={p.role} onChange={(e) => setDraft(setRole(draft, p.key, e.target.value as Role))} aria-label={`Use ${label} as`}>
                    <option value="control">Control</option>
                    <option value="checkpoint">Checkpoint</option>
                  </select>
                </td>
                {(["x", "y", "z"] as const).map((k) => (
                  <td key={k}><input type="text" inputMode="decimal" value={p[k]} size={12} onChange={(e) => setDraft(updatePoint(draft, p.key, k, e.target.value))} aria-label={`${label} ${k.toUpperCase()}`} /></td>
                ))}
                <td className={(counts[p.key] ?? 0) < 3 ? "warn" : undefined}>{(counts[p.key] ?? 0) < 3 ? `${counts[p.key] ?? 0} of 3` : counts[p.key]}</td>
                <td><Button variant="ghost" onClick={() => { setDraft(deletePoint(draft, p.key)); if (selected === p.key) setSelected(null); }} aria-label={`Delete ${label}`}>Delete</Button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {idErrors.length > 0 && (
        <ul role="alert" className="danger" style={{ marginBottom: 8 }}>{idErrors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      <div className="row">
        <Button onClick={() => { const { draft: next, key } = addPoint(draft); setDraft(next); setSelected(key); }}>Add point</Button>
        <label className="btn btn-secondary file-button">
          Import points
          <input type="file" accept=".csv,.txt" onChange={(e) => void importFile(e)} />
        </label>
        <span className="muted small">A CSV file whose first line names the columns, such as <code>id,x,y,z</code>, or an earlier <code>gcp_list.txt</code> or <code>checkpoints.txt</code>.</span>
      </div>
      {importErrors.length > 0 && <ul role="alert" className="danger" style={{ marginTop: 8 }}>{importErrors.map((m, i) => <li key={i}>{m}</li>)}</ul>}

      <div className="row" style={{ margin: "16px 0 6px" }}>
        <Button disabled={frameIdx === 0} onClick={() => setFrameIdx(frameIdx - 1)}>Previous</Button>
        <select value={frameIdx} style={{ width: "auto" }} onChange={(e) => setFrameIdx(Number(e.target.value))} aria-label="Frame">
          {frames.map((f, i) => <option key={f.name} value={i}>{f.name}{markedFrames.has(f.name) ? " •" : ""}</option>)}
        </select>
        <Button disabled={frameIdx >= frames.length - 1} onClick={() => setFrameIdx(frameIdx + 1)}>Next</Button>
        <span>{frame ? `${frameIdx + 1} of ${frames.length}, ${frame.width}x${frame.height} px` : "No staged frames"}</span>
        <label>Zoom{" "}
          <select value={zoom} style={{ width: "auto" }} onChange={(e) => setZoom(Number(e.target.value))}>{ZOOMS.map((z) => <option key={z} value={z}>{z}x</option>)}</select>
        </label>
        <Button disabled={!selectedOnFrame} onClick={() => selected && frame && setDraft(removeObservation(draft, selected, frame.name))}>
          Remove {selectedName} from this frame
        </Button>
      </div>
      <div style={{ marginBottom: 6 }}>
        {selectedPoint ? <>Click the centre of <strong>{selectedName}</strong>'s marker. Clicking again moves it.</> : "Select a point to mark it."}
        {selectedOnFrame && <> Marked at ({selectedOnFrame.px}, {selectedOnFrame.py}) px.</>}
      </div>
      {imgError && <div role="alert" className="danger">{imgError}</div>}

      <div className="tag-image">
        <div style={{ position: "relative", width: `${100 * zoom}%`, height: `${100 * zoom}%` }}>
          {src && (
            <img ref={imgRef} src={src} alt={frame?.name} onLoad={onImageLoad} onClick={onImageClick} draggable={false}
              // imageOrientation none: pixels must match the raw frame the engine reads, as recorded in the manifest.
              style={{ width: "100%", height: "100%", objectFit: "contain", imageOrientation: "none", cursor: selected ? "crosshair" : "default", display: "block" }} />
          )}
          {src && frame && box.w > 0 && onFrame.map((o) => {
            const { bx, by } = imageToBox(o.px, o.py, frame.width, frame.height, box.w, box.h);
            const active = o.pointKey === selected;
            const name = draft.points.find((p) => p.key === o.pointKey)?.id.trim() || "?";
            return (
              <div key={o.pointKey} className={`mark${active ? " active" : ""}`} style={{ left: bx, top: by }}>
                <i />
                <span>{name}</span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="row" style={{ marginTop: 10 }}>
        <Button variant="primary" disabled={session.pending} onClick={() => void session.export(draft)}>{session.pending ? "Exporting…" : "Export points"}</Button>
        <span>{draft.observations.length} marks on {draft.points.length} points on {markedFrames.size} frames</span>
      </div>
      {errors.length > 0 && (
        <ul role="alert" className="danger" style={{ marginTop: 8 }}>{errors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      {result?.warnings?.length ? <ul className="warn">{result.warnings.map((m, i) => <li key={i}>{m}</li>)}</ul> : null}
      {result?.ok && (
        <div style={{ marginTop: 8 }}>
          {result.path && <p>Exported {result.summary.pointCount} control points with {result.summary.observationCount} marks to <code className="path">{result.path}</code>.</p>}
          {result.checkPath && <p>Exported {result.checkSummary?.pointCount} checkpoints with {result.checkSummary?.observationCount} marks to <code className="path">{result.checkPath}</code>.</p>}
          <p>{session.sel.fromTagger ? "Use “Validate and continue” above to submit them." : "You chose other files above, so these were not selected."}</p>
        </div>
      )}
    </div>
  );
}
