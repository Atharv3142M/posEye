export type Check = { label: string; detail: string; tone: "ok" | "warn" | "danger" | "" };
export type Video = { durationS?: number | null; width?: number | null; height?: number | null; fps?: number | null; sizeBytes?: number };
export type Telemetry = {
  entries: number;
  positions: number;
  firstPositionS?: number | null;
  lastPositionS?: number | null;
  altitudeReferences?: Record<string, number>;
  positionDecimals?: number | null;
};

/** The service refuses a job below this, because frames, the archive and its unpacked copy share the drive. */
export const MIN_FREE_GB = 5;

/** What will happen with these inputs, stated before hours of processing. A "danger" check blocks the start. */
export function preflight(input: {
  video: Video | null;
  videoError: string | null;
  fps: number;
  telemetry: Telemetry | null;
  telemetryError: string | null;
  hasSrt: boolean;
  freeGb: number | null;
  engine: { state: "ready" | "working" | "failed"; title: string };
}): Check[] {
  const { video, videoError, fps, telemetry, telemetryError, hasSrt, freeGb, engine } = input;
  const checks: Check[] = [];

  if (videoError) checks.push({ label: "Video cannot be read", detail: videoError, tone: "danger" });
  else if (!video) checks.push({ label: "Video", detail: "Choose a video to check it.", tone: "" });
  else {
    const parts = [
      video.width && video.height && `${video.width} × ${video.height}`,
      video.fps && `${Number(video.fps.toFixed(2))} fps`,
      video.durationS != null && `${Math.round(video.durationS)} s`,
      video.sizeBytes && `${(video.sizeBytes / 1e6).toFixed(0)} MB`,
    ].filter(Boolean);
    checks.push({ label: "Video is readable", detail: parts.join(", "), tone: "ok" });
    if (video.durationS && fps > 0) {
      const frames = Math.round(video.durationS * Math.min(fps, video.fps || fps));
      checks.push({ label: `Up to ${frames} frames`, detail: "Before blurred and duplicate frames are removed.", tone: "ok" });
    }
  }

  if (telemetryError) checks.push({ label: "Telemetry cannot be read", detail: telemetryError, tone: "danger" });
  else if (!hasSrt) checks.push({ label: "No telemetry", detail: "The model will have relative scale. Distances will not be in metres.", tone: "warn" });
  else if (!telemetry) checks.push({ label: "Telemetry", detail: "Checking the file…", tone: "" });
  else if (telemetry.positions === 0) {
    checks.push({ label: "Telemetry has no GPS positions", detail: `None in ${telemetry.entries} entries. The model will have relative scale.`, tone: "warn" });
  } else {
    checks.push({ label: `${telemetry.positions} GPS positions`, detail: "Scale and position come from the drone’s own GNSS, typically off by metres.", tone: "ok" });
    const { firstPositionS: from, lastPositionS: to, positionDecimals: decimals, altitudeReferences: heights } = telemetry;
    const length = video?.durationS;
    if (from != null && to != null && length && Math.max(from, Math.abs(length - to)) > Math.max(3, length * 0.1)) {
      checks.push({ label: "GPS and video lengths differ", detail: `Positions run from ${Math.round(from)} s to ${Math.round(to)} s; the video lasts ${Math.round(length)} s. Check that both are from the same flight.`, tone: "warn" });
    }
    if (heights && !heights.absolute) {
      checks.push({ label: "No real elevations", detail: `The drone recorded ${heights.relative ? "height above take-off only" : "no altitude"}. The model’s heights will not be elevations.`, tone: "warn" });
    }
    if (decimals != null && decimals <= 4) {
      checks.push({ label: "Coarse positions", detail: `The drone rounded them to about ${Math.round(111000 / 10 ** decimals)} m, so scale and location will be less exact.`, tone: "warn" });
    }
  }

  if (freeGb !== null) {
    checks.push(freeGb < MIN_FREE_GB
      ? { label: "Not enough disk space", detail: `${freeGb.toFixed(1)} GB is free on the projects drive. At least ${MIN_FREE_GB} GB is needed.`, tone: "danger" }
      : { label: `${freeGb.toFixed(0)} GB free`, detail: "On the drive that holds projects.", tone: "ok" });
  }

  checks.push(engine.state === "ready"
    ? { label: "Engine ready", detail: "Everything runs on this computer.", tone: "ok" }
    : { label: engine.title, detail: "Processing can start when the engine is ready. See Projects for progress.", tone: "danger" });
  return checks;
}
