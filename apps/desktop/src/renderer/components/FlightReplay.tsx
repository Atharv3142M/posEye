import { useEffect, useRef, useState } from "react";
import { apiBaseSync, apiFetch, errorText, fetchJson } from "../api";
import type { Selection } from "../utils/map";
import { OUTCOME_COLOR, OUTCOME_LABEL, formatReplayTime, nearestRow, rowAction, rowSelection, stepKept, tooFewFrames, type FrameOverride, type OverrideView, type ReplayData, type ReplayRow } from "../utils/replay";
import Button from "./Button";

type Props = { jobId: string; onSelect: (selection: Selection) => void; open?: boolean };

type Change = { index: number; before: FrameOverride | null };
const JSON_HEADERS = { "Content-Type": "application/json" };

/** Plain words for the refusals the project gives when a change cannot be made. */
function plainError(e: unknown): string {
  const text = errorText(e);
  if (text.includes("Video not found")) return "The original video is no longer where the project was made, so it cannot be processed again.";
  return text;
}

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
  const [video, setVideo] = useState<{ status: "checking" } | { status: "ready" } | { status: "missing"; message: string }>({ status: "checking" });
  const [view, setView] = useState<OverrideView | null>(null);
  const [history, setHistory] = useState<Change[]>([]); // this session's changes, newest last, for undo
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const fromVideo = useRef(false); // the player moved the replay, so the seek that follows would only repeat it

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

  const loadView = () => fetchJson<OverrideView>(`/jobs/${encodeURIComponent(jobId)}/overrides`).then(setView);

  useEffect(() => {
    setHistory([]);
    setMessage(null);
    setView(null);
    loadView().catch((e) => setMessage(plainError(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  useEffect(() => {
    let live = true;
    setVideo({ status: "checking" });
    apiFetch(`/jobs/${encodeURIComponent(jobId)}/replay/video`, { headers: { Range: "bytes=0-0" } })
      .then(async (res) => {
        if (!live) return;
        if (res.ok) { setVideo({ status: "ready" }); return; }
        const body = await res.json().catch(() => null);
        setVideo({ status: "missing", message: typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}` });
      })
      .catch((e) => live && setVideo({ status: "missing", message: errorText(e) }));
    return () => { live = false; };
  }, [jobId]);

  // Seeking the player to the frame chosen in the replay. A move made by the player itself is not sent back.
  useEffect(() => {
    const player = videoRef.current;
    if (!player || video.status !== "ready" || current?.timeS == null) return;
    if (fromVideo.current) { fromVideo.current = false; return; }
    if (Math.abs(player.currentTime - current.timeS) > 0.05) player.currentTime = current.timeS;
  }, [current, video.status]);

  const name = current?.name ?? null;
  useEffect(() => {
    if (!name || video.status === "ready") { setPicture(null); return; }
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
  }, [jobId, name, video.status]);

  /** Moves the replay; when following, the map and 3D view move to the same frame. Only user moves select, never the first load. */
  const choose = (row: ReplayRow | null) => {
    setCurrent(row);
    if (!follow) return;
    const selection = rowSelection(row);
    if (selection) onSelect(selection);
  };

  /** Saves one frame's change (or removes it, when action is null), and remembers what it was for undo. */
  const change = async (index: number, action: "exclude" | "include" | null) => {
    if (!view) return;
    const before = view.overrides.find((o) => o.index === index) ?? null;
    setBusy(true);
    setMessage(null);
    try {
      const path = `/jobs/${encodeURIComponent(jobId)}/overrides`;
      if (action == null) await fetchJson(`${path}/${index}`, { method: "DELETE" });
      else await fetchJson(path, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({
        index, action, reason: action === "exclude" ? "Left out in the replay" : "Put back from the video in the replay",
      }) });
      setHistory((h) => [...h, { index, before }]);
      await loadView();
      setMessage(action == null ? "Change removed." : action === "exclude" ? "Frame left out. Process again to use it." : "Frame put back from the video. Process again to use it.");
    } catch (e) {
      setMessage(plainError(e));
    } finally {
      setBusy(false);
    }
  };

  const undo = async () => {
    const last = history[history.length - 1];
    if (!last) return;
    setBusy(true);
    setMessage(null);
    try {
      const path = `/jobs/${encodeURIComponent(jobId)}/overrides`;
      if (last.before == null) await fetchJson(`${path}/${last.index}`, { method: "DELETE" });
      else await fetchJson(path, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ index: last.index, action: last.before.action, reason: last.before.reason }) });
      setHistory((h) => h.slice(0, -1));
      await loadView();
      setMessage("Last change undone.");
    } catch (e) {
      setMessage(plainError(e));
    } finally {
      setBusy(false);
    }
  };

  /** Starts a new run with the changes. The project it repeats is kept as it was. */
  const processAgain = async () => {
    setBusy(true);
    setMessage(null);
    try {
      const started = await fetchJson<{ name: string }>(`/jobs/${encodeURIComponent(jobId)}/reproduce`, { method: "POST" });
      setMessage(`Started a new run, "${started.name}". The earlier result is kept; find it in Projects.`);
    } catch (e) {
      setMessage(plainError(e));
    } finally {
      setBusy(false);
    }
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
        {counts.kept ?? 0} kept, {counts.blurred ?? 0} too blurry, {counts["little-movement"] ?? 0} barely moved, {counts.unreadable ?? 0} unreadable{(counts["left-out"] ?? 0) > 0 ? `, ${counts["left-out"]} left out by you` : ""}.
      </p>
      {data.notice && <p className="muted small">{data.notice}</p>}
      {video.status === "ready" && (
        <video ref={videoRef} className="replay-video" src={`${apiBaseSync()}/jobs/${encodeURIComponent(jobId)}/replay/video`} controls preload="metadata"
          aria-label="Flight video" onTimeUpdate={(e) => {
            const row = nearestRow(rows, e.currentTarget.currentTime);
            if (row && row !== current) { fromVideo.current = true; choose(row); }
          }}
          onError={() => setVideo({ status: "missing", message: "This video format cannot be played here. The replay shows frame pictures only." })} />
      )}
      {video.status === "missing" && <p className="muted small">{video.message}</p>}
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
      {video.status !== "ready" && current?.name && picture?.name === current.name && (
        <img className="replay-picture" src={picture.url} alt={`Kept frame ${current.name} at ${formatReplayTime(current.timeS)}`} />
      )}
      <div className="row">
        <Button variant="primary" disabled={!linked} onClick={() => linked && onSelect(linked)} title="Show this frame on the map and in 3D">Show on map and in 3D</Button>
      </div>
      {view && (
        <section className="replay-changes" aria-label="Changes for the next run">
          <p className="small">
            {view.pendingChanges === 0 ? "No changes since the last run." : `${view.pendingChanges} ${view.pendingChanges === 1 ? "change" : "changes"} not processed yet.`}
          </p>
          <div className="row">
            {current && current.index != null && (() => {
              const changed = view.overrides.find((o) => o.index === current.index);
              const action = rowAction(current, changed);
              if (!action) return <p className="muted small">This frame cannot be changed: it was dropped and has no time in the video.</p>;
              if (action.kind === "undo") return <Button disabled={busy} onClick={() => change(current.index as number, null)} title="Take this frame's change out of the next run">Remove this change</Button>;
              if (action.kind === "exclude") return <Button disabled={busy} onClick={() => change(current.index as number, "exclude")} title="Do not use this frame in the next run">Leave out this frame</Button>;
              return <Button disabled={busy} onClick={() => change(current.index as number, "include")} title="Take this dropped frame again from the video and use it in the next run">Put this frame back</Button>;
            })()}
            <Button disabled={busy || history.length === 0} onClick={undo} title="Undo the last change made in this replay">Undo last change</Button>
            <Button variant="primary" disabled={busy || view.pendingChanges === 0 || tooFewFrames(view) !== null} onClick={processAgain} title="Run the project again with these changes. The earlier result is kept.">Process again with these changes</Button>
          </div>
          {tooFewFrames(view) && <p className="small" role="alert">{tooFewFrames(view)}</p>}
          <p className="small" role="status" aria-live="polite">{message ?? ""}</p>
        </section>
      )}
    </details>
  );
}
