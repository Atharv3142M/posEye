import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { apiFetch } from "../api";
import Button from "./Button";
import {
  addPoint, boxToImage, deletePoint, framesPerPoint, imageToBox, loadDraft, placeObservation, pointIdErrors,
  removeObservation, saveDraft, setCrs, updatePoint, type ExportSession, type TagDraft,
} from "../utils/gcpTagger";

type Frame = { name: string; width: number; height: number };

const ZOOMS = [1, 2, 4];

/** In-app tagging of surveyed control points on the job's staged frames. Export only: it writes gcp_list.txt and submits nothing. */
export default function GcpTagger({ jobId, frames, session }: { jobId: string; frames: Frame[]; session: ExportSession }) {
  const [draft, setDraftState] = useState<TagDraft>(() => loadDraft(jobId));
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

  useEffect(() => { session.revision = draft.revision; }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function setDraft(next: TagDraft) {
    setDraftState(next);
    saveDraft(jobId, next);
    session.draftChanged(next.revision);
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
      <div role="note" className="notice is-warn" style={{ marginBottom: 12 }}>
        Tags are kept only while posEye stays open. Closing the app or restarting it loses them: export <code>gcp_list.txt</code> to keep your work.
      </div>

      <label className="field" style={{ marginBottom: 12, maxWidth: 420 }}>
        Coordinate system (line 1 of the file)
        <input type="text" value={draft.crsHeader} placeholder="EPSG:32633 or WGS84 UTM 33N or +proj=…"
          onChange={(e) => setDraft(setCrs(draft, e.target.value))} />
      </label>

      <table className="points" style={{ marginBottom: 8 }}>
        <thead><tr><th></th><th>Point ID</th><th>X</th><th>Y</th><th>Z</th><th>Frames</th><th></th></tr></thead>
        <tbody>
          {draft.points.map((p, i) => {
            const label = p.id.trim() || `row ${i + 1}`;
            return (
              <tr key={p.key} className={p.key === selected ? "selected" : undefined}>
                <td><input type="radio" name={`gcp-point-${jobId}`} checked={p.key === selected} onChange={() => setSelected(p.key)} aria-label={`Select ${label} for marking`} /></td>
                <td><input type="text" value={p.id} size={8} onChange={(e) => setDraft(updatePoint(draft, p.key, "id", e.target.value))} aria-label={`Point ID, row ${i + 1}`} /></td>
                {(["x", "y", "z"] as const).map((k) => (
                  <td key={k}><input type="text" inputMode="decimal" value={p[k]} size={12} onChange={(e) => setDraft(updatePoint(draft, p.key, k, e.target.value))} aria-label={`${label} ${k.toUpperCase()}`} /></td>
                ))}
                <td className={(counts[p.key] ?? 0) < 3 ? "warn" : undefined}>{counts[p.key] ?? 0} of 3</td>
                <td><Button variant="ghost" onClick={() => { setDraft(deletePoint(draft, p.key)); if (selected === p.key) setSelected(null); }} aria-label={`Delete ${label}`}>Delete</Button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {idErrors.length > 0 && (
        <ul role="alert" className="danger" style={{ marginBottom: 8 }}>{idErrors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      <Button onClick={() => { const { draft: next, key } = addPoint(draft); setDraft(next); setSelected(key); }}>Add point</Button>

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
        <Button variant="primary" disabled={session.pending} onClick={() => void session.export(draft)}>{session.pending ? "Exporting…" : "Export gcp_list.txt"}</Button>
        <span>{draft.observations.length} observations of {draft.points.length} points on {markedFrames.size} frames</span>
      </div>
      {errors.length > 0 && (
        <ul role="alert" className="danger" style={{ marginTop: 8 }}>{errors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      {result?.warnings?.length ? <ul className="warn">{result.warnings.map((m, i) => <li key={i}>{m}</li>)}</ul> : null}
      {result?.ok && (
        <div style={{ marginTop: 8 }}>
          Exported {result.summary.pointCount} control points, {result.summary.observationCount} observations in {result.summary.framesReferenced} frames to{" "}
          <code className="path">{result.path}</code>.
          {session.sel.taggerPath ? " It is now the selected GCP file; use “Validate and continue” above to check and submit it." : " You chose another GCP file, so this export was not selected."}
        </div>
      )}
    </div>
  );
}
