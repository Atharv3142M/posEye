/** Jobs that are still doing work, for the app-wide indicator. Finished, failed, cancelled and interrupted jobs are not shown. */
const DONE = new Set(["ready", "cancelled", "error", "interrupted"]);

export type ActiveJob = { id: string; name: string; stage: string; percent: number; message: string };

export function activeJobs<T extends ActiveJob>(jobs: T[]): T[] {
  return jobs.filter((job) => !DONE.has(job.stage));
}

/** The percent to show, clamped to 0 to 100; a missing value shows as an unknown amount of work. */
export function progressText(percent: number | null | undefined): string | null {
  if (percent == null || !Number.isFinite(percent)) return null;
  return `${Math.round(Math.min(100, Math.max(0, percent)))}%`;
}
