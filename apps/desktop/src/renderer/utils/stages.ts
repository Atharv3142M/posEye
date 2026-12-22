/** Pipeline stages in order. Every screen names a stage from this list, never by its raw id. */
export const STAGES = [
  { id: "queued", label: "Queued" },
  { id: "validating", label: "Check video" },
  { id: "extracting", label: "Extract frames" },
  { id: "filtering", label: "Remove blurred and duplicate frames" },
  { id: "geotagging", label: "Add GPS positions" },
  { id: "masking", label: "Mask moving objects" },
  { id: "awaiting_gcp", label: "Add ground control points" },
  { id: "uploading", label: "Send frames to the engine" },
  { id: "reconstructing", label: "Reconstruct" },
  { id: "postprocessing", label: "Unpack results" },
  { id: "converting", label: "Prepare 3D model" },
  { id: "ready", label: "Done" },
];

/** The engine's preset names, as the operator chose them. */
export const QUALITY: Record<string, string> = { low: "Fast", medium: "Balanced", high: "High", ultra: "Ultra" };

const ENDED: Record<string, { label: string; tone: string }> = {
  ready: { label: "Completed", tone: "ok" },
  error: { label: "Failed", tone: "danger" },
  interrupted: { label: "Interrupted", tone: "danger" },
  cancelled: { label: "Cancelled", tone: "" },
};

export const hasEnded = (stage: string) => stage in ENDED;

export function jobState(stage: string): { label: string; tone: string } {
  if (ENDED[stage]) return ENDED[stage];
  if (stage === "queued") return { label: "Queued", tone: "" };
  if (stage === "awaiting_gcp") return { label: "Waiting for ground control", tone: "warn" };
  return { label: "Processing", tone: "active" };
}

/** Index of the stage a job stopped in: the last one it reported before ending. */
export function stoppedAt(order: string[], events: Array<{ stage: string }>): number {
  for (let i = events.length - 1; i >= 0; i--) {
    const at = order.indexOf(events[i].stage);
    if (at >= 0) return at;
  }
  return -1;
}
