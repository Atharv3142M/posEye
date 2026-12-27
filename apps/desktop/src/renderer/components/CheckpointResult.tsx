import type { Job } from "../api";
import { checkNotes, checkResult, metres, signed } from "../utils/checkpoints";

/** How far the finished model is from surveyed points the engine never got. Shows nothing for a project without them. */
export default function CheckpointResult({ job }: { job: Pick<Job, "accuracy" | "gcp"> }) {
  const result = checkResult(job);
  if (!result) return null;
  const { stats, rows, warnings, problem } = result;
  return (
    <section className="section">
      <h2>Error at checkpoints</h2>
      {problem && <p role="alert" className="danger" style={{ marginBottom: 8 }}>{problem}</p>}
      {stats && (
        <dl className="facts">
          <dt>Horizontal (RMS)</dt><dd>{metres(stats.rmsXY)}</dd>
          <dt>Height (RMS)</dt><dd>{metres(stats.rmsZ)}</dd>
          <dt>Together (RMS)</dt><dd><strong>{metres(stats.rms3D)}</strong></dd>
          <dt>Largest</dt><dd>{metres(stats.max3D)}</dd>
        </dl>
      )}
      {rows.length > 0 && (
        <table className="errors">
          <thead><tr><th scope="col">Point</th><th scope="col">East</th><th scope="col">North</th><th scope="col">Height</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row">{r.id}</th>
                {r.problem ? <td colSpan={3} className="reason">{r.problem}</td> : [r.dx, r.dy, r.dz].map((v, i) => <td key={i}>{signed(v!)}</td>)}
              </tr>
            ))}
          </tbody>
          {stats && <caption>In metres. Plus means the model lies too far east, north or high.</caption>}
        </table>
      )}
      {warnings.map((w) => <p key={w} className="warn" style={{ marginTop: 8 }}>{w}</p>)}
      <div className="stack muted" style={{ gap: 6, marginTop: 8 }}>{checkNotes(result, job).map((n) => <p key={n}>{n}</p>)}</div>
    </section>
  );
}
