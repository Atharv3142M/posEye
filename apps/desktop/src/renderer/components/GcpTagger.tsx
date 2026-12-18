import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent } from "react";
import { apiFetch, fetchJson } from "../api";
import Button from "./Button";
import {
  boxToImage, exportBody, framesPerPoint, imageToBox, loadDraft, placeObservation, removeObservation, saveDraft,
  type TagDraft,
} from "../utils/gcpTagger";

type Frame = { name: string; width: number; height: number };
type ExportResult = { ok: boolean; errors: string[]; warnings: string[]; summary: Record<string, any>; path: string | null };

const ZOOMS = [1, 2, 4];

/** In-app tagging of surveyed control points on the job's staged frames. Export only: it writes gcp_list.txt and submits nothing. */
export default function GcpTagger({ jobId, frames, onExported }: { jobId: string; frames: Frame[]; onExported: (path: string | null) => void }) {
  const [draft, setDraftState] = useState<TagDraft>(() => loadDraft(jobId));
  const [selected, setSelected] = useState<string | null>(draft.points[0]?.id ?? null);
  const [frameIdx, setFrameIdx] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [src, setSrc] = useState<string | null>(null);
  const [imgError, setImgError] = useState<string | null>(null);
  const [box, setBox] = useState({ w: 0, h: 0 });
  const [result, setResult] = useState<ExportResult | null>(null);
  const [localErrors, setLocalErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const imgRef = useRef<HTMLImageElement>(null);
  const frame = frames[frameIdx];

  function setDraft(next: TagDraft) {
    setDraftState(next);
    saveDraft(jobId, next);
    // Any edit makes an earlier export stale.
    setResult(null);
    onExported(null);
  }

  useEffect(() => {
    if (!frame) return;
    let url: string | null = null;
    let live = true;
    setSrc(null);
    setImgError(null);
    apiFetch(`/jobs/${encodeURIComponent(jobId)}/frames/${encodeURIComponent(frame.name)}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        if (!live) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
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
    if (hit) setDraft({ ...draft, observations: placeObservation(draft.observations, selected, frame.name, hit.px, hit.py) });
  }

  function updatePoint(i: number, field: "id" | "x" | "y" | "z", value: string) {
    const old = draft.points[i];
    const points = draft.points.map((p, j) => (j === i ? { ...p, [field]: value } : p));
    // Renaming a point keeps its observations.
    const observations = field === "id" ? draft.observations.map((o) => (o.pointId === old.id ? { ...o, pointId: value } : o)) : draft.observations;
    if (field === "id" && selected === old.id) setSelected(value);
    setDraft({ ...draft, points, observations });
  }

  function addPoint() {
    let n = draft.points.length + 1;
    while (draft.points.some((p) => p.id === `GCP${n}`)) n++;
    const id = `GCP${n}`;
    setDraft({ ...draft, points: [...draft.points, { id, x: "", y: "", z: "" }] });
    setSelected(id);
  }

  function deletePoint(i: number) {
    const id = draft.points[i].id;
    setDraft({ ...draft, points: draft.points.filter((_, j) => j !== i), observations: draft.observations.filter((o) => o.pointId !== id) });
    if (selected === id) setSelected(null);
  }

  async function doExport() {
    const { body, errors } = exportBody(draft);
    setLocalErrors(errors);
    setResult(null);
    onExported(null);
    if (!body) return;
    setBusy(true);
    try {
      const res = await fetchJson<ExportResult>(`/jobs/${encodeURIComponent(jobId)}/gcp/export`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      setResult(res);
      onExported(res.ok ? res.path : null);
    } catch (e) {
      setLocalErrors([String(e)]);
    } finally {
      setBusy(false);
    }
  }

  const counts = framesPerPoint(draft.observations);
  const onFrame = frame ? draft.observations.filter((o) => o.frame === frame.name) : [];
  const selectedOnFrame = onFrame.find((o) => o.pointId === selected);
  const markedFrames = new Set(draft.observations.map((o) => o.frame));
  const errors = [...localErrors, ...(result?.errors ?? [])];

  return (
    <div style={{ marginTop: 12 }}>
      <div role="note" style={{ fontSize: 12, padding: 8, marginBottom: 10, border: "1px solid #eab308", borderRadius: 6 }}>
        Tags are kept only while posEye stays open. Closing the app or restarting it loses them: export <code>gcp_list.txt</code> to keep your work.
      </div>

      <label style={{ fontSize: 12, display: "block", marginBottom: 8 }}>
        Coordinate system header (line 1 of the file){" "}
        <input type="text" value={draft.crsHeader} placeholder="EPSG:32633 or WGS84 UTM 33N or +proj=…" style={{ width: 300 }}
          onChange={(e) => setDraft({ ...draft, crsHeader: e.target.value })} />
      </label>

      <table style={{ fontSize: 12, borderCollapse: "collapse", marginBottom: 8 }}>
        <thead><tr><th></th><th>Point ID</th><th>X</th><th>Y</th><th>Z</th><th>Frames</th><th></th></tr></thead>
        <tbody>
          {draft.points.map((p, i) => (
            <tr key={i} style={{ background: p.id === selected ? "rgba(59,130,246,0.15)" : undefined }}>
              <td><input type="radio" name={`gcp-point-${jobId}`} checked={p.id === selected} onChange={() => setSelected(p.id)} aria-label={`Select ${p.id} for marking`} /></td>
              <td><input type="text" value={p.id} size={8} onChange={(e) => updatePoint(i, "id", e.target.value)} aria-label="Point ID" /></td>
              {(["x", "y", "z"] as const).map((k) => (
                <td key={k}><input type="text" inputMode="decimal" value={p[k]} size={12} onChange={(e) => updatePoint(i, k, e.target.value)} aria-label={`${p.id} ${k.toUpperCase()}`} /></td>
              ))}
              <td style={{ textAlign: "center", color: (counts[p.id] ?? 0) < 3 ? "#eab308" : undefined }}>{counts[p.id] ?? 0}</td>
              <td><Button variant="ghost" onClick={() => deletePoint(i)} aria-label={`Delete ${p.id}`}>Delete</Button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <Button onClick={addPoint}>Add point</Button>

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
        <Button disabled={!selectedOnFrame} onClick={() => selected && frame && setDraft({ ...draft, observations: removeObservation(draft.observations, selected, frame.name) })}>
          Remove {selected ?? "point"} from this frame
        </Button>
      </div>
      <div style={{ fontSize: 12, marginBottom: 6 }}>
        {selected ? <>Click the centre of <strong>{selected}</strong>'s marker. Clicking again moves it.</> : "Select a point to mark it."}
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
          {frame && box.w > 0 && onFrame.map((o) => {
            const { bx, by } = imageToBox(o.px, o.py, frame.width, frame.height, box.w, box.h);
            const active = o.pointId === selected;
            return (
              <div key={o.pointId} style={{ position: "absolute", left: bx, top: by, pointerEvents: "none", transform: "translate(-50%, -50%)" }}>
                <div style={{ width: 14, height: 14, borderRadius: "50%", border: `2px solid ${active ? "#22c55e" : "#f97316"}`, boxShadow: "0 0 0 1px #000" }} />
                <span style={{ position: "absolute", left: 12, top: -14, fontSize: 11, color: "#fff", textShadow: "0 0 2px #000", whiteSpace: "nowrap" }}>{o.pointId}</span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="row" style={{ gap: 8, marginTop: 10, alignItems: "center" }}>
        <Button variant="primary" disabled={busy} onClick={() => void doExport()}>{busy ? "Exporting…" : "Export gcp_list.txt"}</Button>
        <span style={{ fontSize: 12 }}>{draft.observations.length} observations of {draft.points.length} points on {markedFrames.size} frames</span>
      </div>
      {errors.length > 0 && (
        <ul role="alert" style={{ color: "var(--text-danger)", fontSize: 12, marginTop: 8 }}>{errors.map((m, i) => <li key={i}>{m}</li>)}</ul>
      )}
      {result?.warnings?.length ? <ul style={{ color: "#eab308", fontSize: 12 }}>{result.warnings.map((m, i) => <li key={i}>{m}</li>)}</ul> : null}
      {result?.ok && (
        <div style={{ fontSize: 12, marginTop: 6 }}>
          Exported {result.summary.pointCount} control points, {result.summary.observationCount} observations in {result.summary.framesReferenced} frames to{" "}
          <code style={{ wordBreak: "break-all" }}>{result.path}</code>. It is now the selected GCP file; use “Validate and continue” above to check and submit it.
        </div>
      )}
    </div>
  );
}
