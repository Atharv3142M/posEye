import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { errorText, fetchJson, type Job } from "../api";
import Button from "../components/Button";

// Change through several finished projects of one site, earliest first. See Docs/MAP_VIEW.md, Site history.
type Cells = { unknownM2: number; notMeasuredM2: number; indeterminateM2: number; raisedM2: number; loweredM2: number };
type Step = {
  from: number; to: number; refused: string | null; provisional?: boolean;
  fillM3?: number | null; cutM3?: number | null; netM3?: number | null; volumes?: "shown" | "withheld"; withheldReason?: string | null; cells?: Cells;
};
type Series = { thresholdM: number; projects: number; steps: Step[]; sinceFirst: Step[] };

const volume = (v: number | null | undefined) => (v === null || v === undefined ? "withheld" : `${Math.round(v).toLocaleString()} m³`);

function StepRow({ step, names }: { step: Step; names: string[] }) {
  return (
    <tr>
      <td>{names[step.from]} → {names[step.to]}</td>
      {step.refused ? (
        <td colSpan={4} style={{ color: "#8a1c1c" }}>Not compared: {step.refused}</td>
      ) : (
        <>
          <td>{volume(step.fillM3)}</td>
          <td>{volume(step.cutM3)}</td>
          <td>{volume(step.netM3)}</td>
          <td>
            {step.provisional && <strong>Provisional. </strong>}
            {step.withheldReason ? <span>{step.withheldReason}</span> : "Shown."}
          </td>
        </>
      )}
    </tr>
  );
}

export default function Series() {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [result, setResult] = useState<Series | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetchJson<Job[]>("/jobs").then((all) => {
      const ready = all.filter((j) => j.stage === "ready" && j.isGeoreferenced).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
      setJobs(ready);
    }).catch((e) => setFailure(errorText(e)));
  }, []);

  const ordered = useMemo(() => jobs.filter((j) => picked.includes(j.id)), [jobs, picked]);
  const names = ordered.map((j) => j.name);

  function toggle(id: string) {
    setResult(null);
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  }

  async function compare() {
    setBusy(true); setFailure(null);
    try {
      const query = ordered.map((j) => `jobs=${encodeURIComponent(j.id)}`).join("&");
      setResult(await fetchJson<Series>(`/series?${query}`));
    } catch (e) {
      setFailure(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main style={{ display: "flex", flexDirection: "column", gap: 12, padding: 16, minHeight: 0 }}>
      <header style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <Button variant="ghost" onClick={() => navigate("/projects")}>Back to projects</Button>
        <h1 style={{ margin: 0, fontSize: 20 }}>Change through several flights</h1>
      </header>
      <p style={{ margin: 0 }}>Pick three or more finished projects of one site. Each is compared with the one before it and with the first, earliest first.</p>

      {failure && <p role="alert" style={{ color: "#8a1c1c", margin: 0 }}>{failure}</p>}
      {!jobs.length && !failure && <p style={{ margin: 0 }}>No finished, georeferenced projects yet.</p>}

      <fieldset style={{ border: "1px solid #c8c8c4", borderRadius: 6, padding: 12, display: "flex", flexDirection: "column", gap: 6 }}>
        <legend>Projects</legend>
        {jobs.map((j) => (
          <label key={j.id} style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
            <input type="checkbox" checked={picked.includes(j.id)} onChange={() => toggle(j.id)} />
            {j.name}
            <span className="muted small">{new Date(j.createdAt).toLocaleDateString()}</span>
          </label>
        ))}
      </fieldset>

      <div>
        <Button variant="primary" disabled={picked.length < 3 || busy} onClick={compare}>
          {busy ? "Comparing…" : `Compare ${picked.length} projects`}
        </Button>
        {picked.length > 0 && picked.length < 3 && <span className="muted small" style={{ marginLeft: 8 }}>Pick at least three.</span>}
      </div>

      {result && (
        <section aria-label="Series result" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          <h2 style={{ margin: 0, fontSize: 16 }}>Each step</h2>
          <table>
            <thead><tr><th>Pair</th><th>Fill</th><th>Cut</th><th>Net</th><th>Status</th></tr></thead>
            <tbody>{result.steps.map((s) => <StepRow key={`${s.from}-${s.to}`} step={s} names={names} />)}</tbody>
          </table>
          <h2 style={{ margin: 0, fontSize: 16 }}>Each against the first</h2>
          <table>
            <thead><tr><th>Pair</th><th>Fill</th><th>Cut</th><th>Net</th><th>Status</th></tr></thead>
            <tbody>{result.sinceFirst.map((s) => <StepRow key={`${s.from}-${s.to}`} step={s} names={names} />)}</tbody>
          </table>
          <p className="muted small" style={{ margin: 0 }}>Changes under {result.thresholdM.toFixed(1)} m are not counted. A step that is not compared gives its reason and the others still show.</p>
        </section>
      )}
    </main>
  );
}
