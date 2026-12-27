/** What the checkpoints say about a project, in words that claim no more than the record holds. */
import type { Job } from "../api";

export type CheckRow = {
  id: string; framesMarked: number; framesUsed: number; problem: string | null;
  dx?: number; dy?: number; dz?: number; error2D?: number; error3D?: number; marking3D?: number; worstPixels?: number;
};
type Stats = { count: number; rmsX: number; rmsY: number; rmsZ: number; rmsXY: number; rms3D: number; max3D: number };
export type CheckResult = { submitted: number; stats: Stats | null; rows: CheckRow[]; warnings: string[]; problem: string | null };

/** Null when the project had no checkpoints. */
export function checkResult(job: Pick<Job, "accuracy">): CheckResult | null {
  const report = job.accuracy?.checkpointReport;
  if (!report) return null;
  return { submitted: report.submitted, stats: job.accuracy?.checkpoints ?? null, rows: report.points ?? [], warnings: report.warnings ?? [], problem: report.problem ?? null };
}

/** Metres with a sign, to the centimetre, which is finer than a mark set by hand. */
export const signed = (m: number) => (Math.abs(m) < 0.005 ? "0.00" : `${m < 0 ? "−" : "+"}${Math.abs(m).toFixed(2)}`);
export const metres = (m: number) => `${m.toFixed(2)} m`;

const points = (n: number) => `${n} checkpoint${n === 1 ? "" : "s"}`;

export const shortStatement = (s: Stats) => `${metres(s.rms3D)} RMS error at ${points(s.count)}`;

/** What to keep in mind when reading the numbers. */
export function checkNotes(result: CheckResult, job: Pick<Job, "gcp">): string[] {
  const { stats, submitted, rows } = result;
  if (!stats) return [];
  const marking = Math.max(...rows.map((r) => r.marking3D ?? 0));
  return [
    `The engine did not get these points. The error is where the model puts them minus where the survey does.`,
    ...(stats.count < submitted ? [`${submitted - stats.count} of ${submitted} could not be measured and ${submitted - stats.count === 1 ? "is" : "are"} not in the totals.`] : []),
    `Setting the marks alone can cause up to about ${metres(Math.max(marking, 0.01))} of it. Errors of the survey are included too.`,
    ...(job.gcp?.pointCount ? [] : ["The drone’s GPS placed this model. The height error includes any difference between the drone’s heights and the survey’s. It can exceed 100 m if the drone recorded no real altitude."]),
    ...(stats.count < 30 ? [`With ${points(stats.count)} this is an indication for this model, near these points. Mapping standards ask for at least 30.`] : []),
  ];
}
