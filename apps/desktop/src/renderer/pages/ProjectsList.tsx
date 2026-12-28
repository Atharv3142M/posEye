import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { errorText, fetchJson, formatDateTime, formatDuration, type Job } from "../api";
import Button from "../components/Button";
import EngineSetup from "../components/EngineSetup";
import StatusBadge from "../components/StatusBadge";
import { toast } from "../components/Toast";
import { useEngine } from "../hooks/useEngine";
import { useProjects } from "../hooks/useProject";
import { hasEnded, jobState } from "../utils/stages";

const FILTERS: Record<string, (stage: string) => boolean> = {
  All: () => true,
  "In progress": (stage) => !hasEnded(stage),
  Completed: (stage) => stage === "ready",
  Unfinished: (stage) => hasEnded(stage) && stage !== "ready",
};

export default function ProjectsList() {
  const nav = useNavigate();
  const engine = useEngine();
  const { jobs, error, refresh } = useProjects();
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("All");
  const [shown, setShown] = useState(50);

  const matches = (jobs ?? [])
    .filter((j) => FILTERS[filter](j.stage) && `${j.name} ${j.id}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt));

  async function remove(job: Job) {
    if (!confirm(`Delete “${job.name || job.id}”?\n\nIts frames, 3D model and exports stored by posEye are removed. The original video is kept.`)) return;
    try {
      const done = await fetchJson<{ engineStopping?: boolean }>(`/jobs/${job.id}`, { method: "DELETE" });
      if (done.engineStopping) toast("Deleted. The engine is still stopping the old task, so the next project may wait for it.");
    } catch (err) {
      toast(`Could not delete the project. ${errorText(err)}`, "err");
    }
    await refresh();
  }

  return (
    <main className="page">
      <div className="container">
        <header className="page-head">
          <h1>Projects</h1>
          {jobs?.length !== 0 && <Button variant={engine.state === "failed" ? "secondary" : "primary"} onClick={() => nav("/projects/new")}>New project</Button>}
        </header>

        <EngineSetup engine={engine} />
        {error && engine.phase !== "api_error" && engine.state !== "working" && (
          <p className="notice is-danger" role="alert" style={{ marginBottom: 16 }}>Could not load projects. {error}</p>
        )}

        {jobs?.length === 0 && (
          <div className="empty">
            <h2>Turn a drone video into a 3D model</h2>
            <p className="muted">
              You need one video that moves slowly around or over the subject. Add the drone’s SRT telemetry file if you have it:
              without GPS positions the model has no real-world scale.
            </p>
            <Button variant="primary" onClick={() => nav("/projects/new")}>New project</Button>
          </div>
        )}

        {Boolean(jobs?.length) && (
          <>
            <div className="row" style={{ marginBottom: 12 }}>
              <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search projects" aria-label="Search projects" style={{ width: 240 }} />
              <div className="segmented" role="group" aria-label="Filter by status">
                {Object.keys(FILTERS).map((name) => (
                  <button key={name} type="button" aria-pressed={filter === name} onClick={() => setFilter(name)}>{name}</button>
                ))}
              </div>
            </div>
            <table className="table">
              <thead>
                <tr><th>Name</th><th>Status</th><th>Frames</th><th>Processing time</th><th>Created</th><th><span className="visually-hidden">Actions</span></th></tr>
              </thead>
              <tbody>
                {matches.slice(0, shown).map((j) => (
                  <tr key={j.id}>
                    <td className="name"><Link to={j.stage === "ready" ? `/viewer/${j.id}` : `/processing/${j.id}`}>{j.name || j.id}</Link></td>
                    <td>
                      <StatusBadge stage={j.stage} />
                      {jobState(j.stage).label === "Processing" && <span className="muted"> {Math.round(j.percent)}%</span>}
                    </td>
                    <td className="num">{j.frameCount || "—"}</td>
                    <td className="num">{j.durationSeconds ? formatDuration(j.durationSeconds) : "—"}</td>
                    <td className="num">{formatDateTime(j.createdAt)}</td>
                    <td>
                      <Button
                        variant="ghost"
                        disabled={!hasEnded(j.stage)}
                        title={hasEnded(j.stage) ? undefined : "Cancel processing before deleting"}
                        aria-label={`Delete ${j.name || j.id}`}
                        onClick={() => void remove(j)}
                      >
                        Delete
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {matches.length === 0 && <p className="muted" style={{ padding: "24px 12px" }}>No projects match this search and filter.</p>}
            {shown < matches.length && <Button style={{ marginTop: 12 }} onClick={() => setShown(shown + 50)}>Show more</Button>}
          </>
        )}
      </div>
    </main>
  );
}
