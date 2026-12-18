import type { Job } from "../api";

/** Shown whenever a submitted GCP file produced no engine residuals, whatever scale the model ended up with. */
export default function GcpAlignmentWarning({ job }: { job: Pick<Job, "gcp"> | null | undefined }) {
  if (job?.gcp?.engineResiduals !== "missing") return null;
  return (
    <div role="alert" style={{ marginBottom: 4, color: "var(--text-danger)" }}>
      A GCP file was submitted, but the engine reported no GCP residuals. Do not assume GCP alignment.
    </div>
  );
}
