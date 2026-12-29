import type { Selection, XY } from "./map";

/** The flight replay: every frame the engine was given or left out, read from the project's frame record. See Docs/FLIGHT_REPLAY.md. */
export type ReplayOutcome = "kept" | "blurred" | "little-movement" | "unreadable" | "left-out";

export type ReplayRow = {
  index: number | null; timeS: number | null; outcome: ReplayOutcome; reason: string;
  sharpness: number | null; movement: number | null;
  name: string | null; // the kept picture's file name; null for a dropped frame
  override?: "exclude" | "include" | null; // set when the person changed this frame for the last run
  gps: XY | null; solved: XY | null; height: number | null; // project coordinates; null where there is no position
};

export type ReplayData = {
  georeferenced: boolean; notice: string | null; duration: number | null;
  counts: Record<string, number>; samples: ReplayRow[];
};

export const OUTCOME_LABEL: Record<ReplayOutcome, string> = {
  kept: "Kept", blurred: "Too blurry", "little-movement": "Barely moved", unreadable: "Unreadable", "left-out": "Left out by you",
};

/** The colour of an outcome on the strip. Kept frames stand out; the dropped kinds are told apart by tone. */
export const OUTCOME_COLOR: Record<ReplayOutcome, string> = {
  kept: "#f56a1d", blurred: "#8a8f98", "little-movement": "#c2c7cf", unreadable: "#4b5160", "left-out": "#2f6fd6",
};

/** The row nearest to time t (seconds into the video). Rows are in time order. */
export function nearestRow(rows: ReplayRow[], t: number): ReplayRow | null {
  const timed = rows.filter((r) => r.timeS != null);
  if (!timed.length) return null;
  let low = 0;
  let high = timed.length - 1;
  while (low < high) {
    const mid = (low + high) >> 1;
    if ((timed[mid].timeS as number) < t) low = mid + 1;
    else high = mid;
  }
  const before = timed[Math.max(0, low - 1)];
  const after = timed[low];
  return Math.abs((before.timeS as number) - t) <= Math.abs((after.timeS as number) - t) ? before : after;
}

/** The kept row before or after the given row, so a step skips the frames that were dropped. */
export function stepKept(rows: ReplayRow[], current: ReplayRow | null, by: 1 | -1): ReplayRow | null {
  const kept = rows.filter((r) => r.outcome === "kept" && r.timeS != null);
  if (!kept.length) return null;
  if (!current || current.timeS == null) return by === 1 ? kept[0] : kept[kept.length - 1];
  const time = current.timeS;
  return by === 1 ? kept.find((r) => (r.timeS as number) > time) ?? kept[0] : [...kept].reverse().find((r) => (r.timeS as number) < time) ?? kept[kept.length - 1];
}

/**
 * What the map and the 3D view should show for a row: a kept frame selects that frame (its engine camera),
 * a dropped frame selects its place on the flight path. Null when the row has no position.
 */
export function rowSelection(row: ReplayRow | null): Selection | null {
  if (!row) return null;
  if (row.name && row.solved) return { frame: row.name };
  const at = row.solved ?? row.gps;
  return at ? { at } : null;
}

export function formatReplayTime(seconds: number | null): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const minutes = Math.floor(seconds / 60);
  const rest = (seconds - minutes * 60).toFixed(1).padStart(4, "0");
  return `${minutes}:${rest}`;
}

/** A frame a person changed for the next run, as the project stores it. */
export type FrameOverride = { index: number; action: "exclude" | "include"; reason: string; at?: string };

/** The project's overrides, and how far they are from the outputs. */
export type OverrideView = {
  overrides: FrameOverride[];
  staleOutputs: { reason: string; added: number[]; removed: number[] } | null;
  engineFrames: number;
  pendingChanges: number;
  minFrames: number;
};

/**
 * What the replay offers for a row. A frame already changed for the next run can be undone. A kept frame can be left out.
 * A dropped frame with a time can be put back from the video. Nothing else is offered.
 */
export function rowAction(row: ReplayRow, changed: FrameOverride | undefined): { kind: "undo" } | { kind: "exclude" } | { kind: "include" } | null {
  if (changed) return { kind: "undo" };
  if (row.index == null) return null;
  if (row.outcome === "kept" || row.outcome === "left-out") return { kind: "exclude" };
  if (row.timeS != null) return { kind: "include" };
  return null;
}

/** The message when the changes would leave too few frames for a run, or null when there are enough. */
export function tooFewFrames(view: Pick<OverrideView, "engineFrames" | "minFrames">): string | null {
  if (view.engineFrames >= view.minFrames) return null;
  return `With these changes only ${view.engineFrames} frames would be left, and at least ${view.minFrames} are needed. Put a frame back or remove a change before processing again.`;
}
