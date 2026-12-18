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
      <div role="note" style={{ fontSize: 12, padding: 8, marginBottom: 10, border: "1px solid #eab308", borderRadius: 6 }}>
        Tags are kept only while posEye stays open. Closing the app or restarting it loses them: export <code>gcp_list.txt</code> to keep your work.
      </div>

      <label style={{ fontSize: 12, display: "block", marginBottom: 8 }}>
        Coordinate system header (line 1 of the file){" "}
        <input type="text" value={draft.crsHeader} placeholder="EPSG:32633 or WGS84 UTM 33N or +proj=…" style={{ width: 300 }}
          onChange={(e) => setDraft(setCrs(draft, e.target.value))} />
      </label>

      <table style={{ fontSize: 12, borderCollapse: "collapse", marginBottom: 8 }}>
        <thead><tr><th></th><th>Point ID</th><th>X</th><th>Y</th><th>Z</th><th>Frames</th><th></th></tr></thead>
        <tbody>
          {draft.points.map((p, i) => {
            const label = p.id.trim() || `row ${i + 1}`;
            return (
              <tr key={p.key} style={{ background: p.key === selected ? "rgba(59,130,246,0.15)" : undefined }}>
                <td><input type="radio" name={`gcp-point-${jobId}`} checked={p.key === selected} onChange={() => setSelected(p.key)} aria-label={`Select ${label} for marking`} /></td>
                <td><input type="text" value={p.id} size={8} onChange={(e) => setDraft(updatePoint(draft, p.key, "id", e.target.value))} aria-label={`Point ID, row ${i + 1}`} /></td>
                {(["x", "y", "z"] as const).map((k) => (
                  <td key={k}><input type="text" inputMode="decimal" value={p[k]} size={12} onChange={(e) => setDraft(updatePoint(draft, p.key, k, e.target.value))} aria-label={`${label} ${k.toUpperCase()}`} /></td>
                ))}
                <td style={{ textAlign: "center", color: (counts[p.key] ?? 0) < 3 ? "#eab308" : undefined }}>{counts[p.key] ?? 0}</td>
                <td><Button variant="ghost" onClick={() => { setDraft(deletePoint(draft, p.key)); if (selected === p.key) setSelected(null); }} aria-label={`Delete ${label}`}>Delete</Button></td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {idErrors.length > 0 && (
        <ul role="alert" style={{ color: "var(--text-danger)", fontSize: 12, margin: "0 0 8px" }}>{idErrors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      <Button onClick={() => { const { draft: next, key } = addPoint(draft); setDraft(next); setSelected(key); }}>Add point</Button>

      <div className="row" style={{ gap: 8, alignItems: "center", margin: "12px 0 6px", flexWrap: "wrap" }}>
        <Button disabled={frameIdx === 0} onClick={() => setFrameIdx(frameIdx - 1)}>Previous</Button>
        <select value={frameIdx} style={{ width: "auto" }} onChange={(e) => setFrameIdx(Number(e.target.value))} aria-label="Frame">
          {frames.map((f, i) => <option key={f.name} value={i}>{f.name}{markedFrames.has(f.name) ? " •" : ""}</option>)}
        </select>
        <Button disabled={frameIdx >= frames.length - 1} onClick={() => setFrameIdx(frameIdx + 1)}>Next</Button>
        <span style={{ fontSize: 12 }}>{frame ? `${frameIdx + 1} of ${frames.length}, ${frame.width}x${frame.height} px` : "No staged frames"}</span>
        <label style={{ fontSize: 12 }}>Zoom{" "}
          <select value={zoom} style={{ width: "auto" }} onChange={(e) => setZoom(Number(e.target.value))}>{ZOOMS.map((z) => <option key={z} value={z}>{z}x</option>)}</select>
        </label>
        <Button disabled={!selectedOnFrame} onClick={() => selected && frame && setDraft(removeObservation(draft, selected, frame.name))}>
          Remove {selectedName} from this frame
        </Button>
      </div>
      <div style={{ fontSize: 12, marginBottom: 6 }}>
        {selectedPoint ? <>Click the centre of <strong>{selectedName}</strong>'s marker. Clicking again moves it.</> : "Select a point to mark it."}
        {selectedOnFrame && <> Marked at ({selectedOnFrame.px}, {selectedOnFrame.py}) px.</>}
      </div>
      {imgError && <div role="alert" style={{ color: "var(--text-danger)", fontSize: 12 }}>{imgError}</div>}

      <div style={{ overflow: "auto", height: "60vh", background: "#000", borderRadius: 6 }}>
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
              <div key={o.pointKey} style={{ position: "absolute", left: bx, top: by, pointerEvents: "none", transform: "translate(-50%, -50%)" }}>
                <div style={{ width: 14, height: 14, borderRadius: "50%", border: `2px solid ${active ? "#22c55e" : "#f97316"}`, boxShadow: "0 0 0 1px #000" }} />
                <span style={{ position: "absolute", left: 12, top: -14, fontSize: 11, color: "#fff", textShadow: "0 0 2px #000", whiteSpace: "nowrap" }}>{name}</span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="row" style={{ gap: 8, marginTop: 10, alignItems: "center" }}>
        <Button variant="primary" disabled={session.pending} onClick={() => void session.export(draft)}>{session.pending ? "Exporting…" : "Export gcp_list.txt"}</Button>
        <span style={{ fontSize: 12 }}>{draft.observations.length} observations of {draft.points.length} points on {markedFrames.size} frames</span>
      </div>
      {errors.length > 0 && (
        <ul role="alert" style={{ color: "var(--text-danger)", fontSize: 12, marginTop: 8 }}>{errors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      {result?.warnings?.length ? <ul style={{ color: "#eab308", fontSize: 12 }}>{result.warnings.map((m, i) => <li key={i}>{m}</li>)}</ul> : null}
      {result?.ok && (
        <div style={{ fontSize: 12, marginTop: 6 }}>
          Exported {result.summary.pointCount} control points, {result.summary.observationCount} observations in {result.summary.framesReferenced} frames to{" "}
          <code style={{ wordBreak: "break-all" }}>{result.path}</code>.
          {session.sel.taggerPath ? " It is now the selected GCP file; use “Validate and continue” above to check and submit it." : " You chose another GCP file, so this export was not selected."}
        </div>
      )}
    </div>
  );
}
