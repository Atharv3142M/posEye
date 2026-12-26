export type Same = Record<"inputs" | "settings" | "software" | "engine" | "frames" | "outputs", boolean | null>;
export type Comparison = { same: Same; differences: Array<{ field: string; a: unknown; b: unknown }> };

const LABELS: Record<keyof Same, string> = {
  inputs: "Input files",
  settings: "Settings",
  software: "Software versions",
  engine: "Engine and options",
  frames: "Frames used",
  outputs: "Exported files",
};

export function comparisonRows(same: Same) {
  return (Object.keys(LABELS) as Array<keyof Same>).map((key) => ({
    label: LABELS[key],
    value: same[key] === null ? "Not recorded" : same[key] ? "Same" : "Different",
  }));
}

/** One sentence on what the comparison means. It never explains more than the two manifests show. */
export function comparisonSummary(same: Same): string {
  const causes = ["inputs", "settings", "software", "engine", "frames"] as const;
  if (same.outputs && causes.every((k) => same[k])) return "Both runs made exactly the same files.";
  const changed = causes.filter((k) => same[k] === false).map((k) => LABELS[k].toLowerCase());
  if (changed.length) return `Not the same: ${changed.join(", ")}.`;
  if (Object.values(same).some((v) => v === null)) return "Some of this was not recorded, so an exact repeat cannot be confirmed.";
  return "Everything that went in was the same. The files differ because the engine does not give identical results every time.";
}
