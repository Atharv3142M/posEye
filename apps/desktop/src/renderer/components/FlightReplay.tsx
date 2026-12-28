import { useEffect, useState } from "react";
import { apiFetch, errorText, fetchJson } from "../api";
import type { Selection } from "../utils/map";
import { OUTCOME_COLOR, OUTCOME_LABEL, formatReplayTime, nearestRow, rowSelection, stepKept, type ReplayData, type ReplayRow } from "../utils/replay";
import Button from "./Button";

type Props = { jobId: string; onSelect: (selection: Selection) => void; open?: boolean };

/**
 * Read-only replay: scrub through the video's frames and see which were kept and why. A kept frame, or a dropped frame
 * with a place on the flight path, can be shown on the map and in 3D through the shared selection.
 */
export default function FlightReplay({ jobId, onSelect, open = false }: Props) {
  const [data, setData] = useState<ReplayData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<ReplayRow | null>(null);
  const [follow, setFollow] = useState(true);
  const [picture, setPicture] = useState<{ name: string; url: string } | null>(null);

  useEffect(() => {
    let live = true;
    setData(null);
    setError(null);
    fetchJson<ReplayData>(`/jobs/${encodeURIComponent(jobId)}/replay`)
      .then((found) => {
        if (!live) return;
        setData(found);
        setCurrent(found.samples.find((r) => r.timeS != null) ?? null);
      })
      .catch((e) => live && setError(errorText(e)));
    return () => { live = false; };
  }, [jobId]);

  const name = current?.name ?? null;
  useEffect(() => {
    if (!name) { setPicture(null); return; }
    let url: string | null = null;
    let live = true;
    apiFetch(`/jobs/${encodeURIComponent(jobId)}/replay/frames/${encodeURIComponent(name)}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        if (!live) return;
        url = URL.createObjectURL(blob);
        setPicture({ name, url });
      })
      .catch(() => live && setPicture(null));
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [jobId, name]);

  /** Moves the replay; when following, the map and 3D view move to the same frame. Only user moves select, never the first load. */
  const choose = (row: ReplayRow | null) => {
    setCurrent(row);
    if (!follow) return;
    const selection = rowSelection(row);
    if (selection) onSelect(selection);
  };

  if (error) return <details className="flight-replay" open={open} aria-label="Flight replay"><summary><h2>Flight replay</h2></summary><p className="muted small">The replay could not be read: {error}</p></details>;
  if (!data) return <details className="flight-replay" open={open} aria-label="Flight replay"><summary><h2>Flight replay</h2></summary><p className="muted small">Reading the frame record…</p></details>;

  const rows = data.samples;
  const duration = data.duration ?? 0;
  const linked = rowSelection(current);
  const counts = data.counts;

  return (
    <details className="flight-replay" open={open} aria-label="Flight replay">
      <summary><h2>Flight replay</h2></summary>
      <p className="muted small">
        {counts.kept ?? 0} kept, {counts.blurred ?? 0} too blurry, {counts["little-movement"] ?? 0} barely moved, {counts.unreadable ?? 0} unreadable.
      </p>
      {data.notice && <p className="muted small">{data.notice}</p>}
      {duration > 0 && (
        <>
          <svg className="replay-strip" viewBox={`0 0 ${rows.length} 1`} preserveAspectRatio="none" aria-hidden="true" focusable="false"
            onClick={(e) => {
              const box = e.currentTarget.getBoundingClientRect();
              choose(nearestRow(rows, Math.max(0, Math.min(1, (e.clientX - box.left) / box.width)) * duration));
            }}>
            {rows.map((row, i) => <rect key={i} x={i} y={0} width={1} height={1} fill={OUTCOME_COLOR[row.outcome]} />)}
          </svg>
          <label className="replay-time">
            <span className="small">Video time {formatReplayTime(current?.timeS ?? null)} of {formatReplayTime(duration)}</span>
            <input type="range" min={0} max={duration} step={0.1} value={current?.timeS ?? 0} aria-label="Video time"
              onChange={(e) => choose(nearestRow(rows, Number(e.target.value)))} />
          </label>
        </>
      )}
      <div className="row">
        <Button disabled={!rows.some((r) => r.outcome === "kept")} onClick={() => choose(stepKept(rows, current, -1))} title="Previous kept frame">Previous kept</Button>
        <Button disabled={!rows.some((r) => r.outcome === "kept")} onClick={() => choose(stepKept(rows, current, 1))} title="Next kept frame">Next kept</Button>
        <Button aria-pressed={follow} onClick={() => setFollow(!follow)} title="Move the map and 3D view to the frame as you scrub">Follow on map</Button>
      </div>
      {current && (
        <dl className="replay-detail">
          <dt>Outcome</dt><dd>{OUTCOME_LABEL[current.outcome]}</dd>
          <dt>Why</dt><dd>{current.reason}</dd>
          {current.sharpness != null && <><dt>Sharpness</dt><dd>{current.sharpness.toFixed(0)}</dd></>}
          {current.movement != null && <><dt>Movement</dt><dd>{current.movement.toFixed(3)}</dd></>}
          <dt>Position</dt>
          <dd>{current.solved ? "Camera placed by the engine" : current.gps ? "On the flight path" : data.georeferenced ? "No position at this time" : "Not shown: no position on Earth"}</dd>
        </dl>
      )}
      {current?.name && picture?.name === current.name && (
        <img className="replay-picture" src={picture.url} alt={`Kept frame ${current.name} at ${formatReplayTime(current.timeS)}`} />
      )}
      <div className="row">
        <Button variant="primary" disabled={!linked} onClick={() => linked && onSelect(linked)} title="Show this frame on the map and in 3D">Show on map and in 3D</Button>
      </div>
    </details>
  );
}
