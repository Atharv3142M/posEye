import { Link } from "react-router-dom";
import type { Job } from "../api";
import { progressText } from "../utils/active-jobs";
import { STAGES } from "../utils/stages";

/** A short notice on screens without the sidebar, pointing to the first running project. */
export default function RunningNotice({ jobs }: { jobs: Job[] }) {
  if (jobs.length === 0) return null;
  const first = jobs[0];
  const stage = STAGES.find((s) => s.id === first.stage)?.label ?? first.stage;
  const pct = progressText(first.percent);
  const text = jobs.length > 1 ? `${jobs.length} projects running` : `${first.name}: ${stage}${pct ? ` ${pct}` : ""}`;
  return <Link className="running-notice" to={`/processing/${first.id}`} aria-label={`Running: ${text}. Open processing.`}>{text}</Link>;
}
