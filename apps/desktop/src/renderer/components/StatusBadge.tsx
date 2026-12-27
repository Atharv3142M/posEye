import { jobState } from "../utils/stages";

export default function StatusBadge({ stage }: { stage: string }) {
  const { label, tone } = jobState(stage);
  return <span className="state"><i className={`dot ${tone}`} aria-hidden="true" />{label}</span>;
}
