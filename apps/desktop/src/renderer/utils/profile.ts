import type { XY } from "./map";

/** The stored heights along a straight line on the map, `step` metres apart. */
export type Profile = { length: number; step: number; dsm: (number | null)[] | null; dtm: (number | null)[] | null };

/** Contour spacings to choose from, in metres. */
export const INTERVALS = [0.25, 0.5, 1, 2, 5, 10, 20, 50, 100];

/** The finest spacing that puts at most about 20 lines between the lowest and the highest ground. */
export const defaultInterval = (low: number, high: number) => INTERVALS.find((i) => i >= (high - low) / 20) ?? INTERVALS[INTERVALS.length - 1];

export function heightRange(profile: Profile): [number, number] | null {
  let lo = Infinity, hi = -Infinity;
  for (const z of [...(profile.dsm ?? []), ...(profile.dtm ?? [])]) if (z != null) { lo = Math.min(lo, z); hi = Math.max(hi, z); }
  return lo <= hi ? [lo, hi] : null;
}

/** Round values from `lo` to `hi`, about `count` of them. */
export function ticks(lo: number, hi: number, count: number): number[] {
  const raw = (hi - lo) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw * 0.999)!;
  const found = [];
  for (let i = Math.ceil(lo / step - 1e-9); i * step <= hi + step * 1e-9; i++) found.push(+(i * step).toPrecision(12));
  return found;
}

/** An SVG path through the heights, with a break wherever the file is empty. */
export function profilePath(heights: (number | null)[], x: (index: number) => number, y: (height: number) => number): string {
  let path = "", drawing = false;
  heights.forEach((z, i) => {
    if (z == null) { drawing = false; return; }
    path += `${drawing ? "L" : "M"}${x(i).toFixed(1)} ${y(z).toFixed(1)}`;
    // A height between two gaps would otherwise be invisible.
    if (!drawing && heights[i + 1] == null) path += "h0.1";
    drawing = true;
  });
  return path;
}

export const along = ([a, b]: [XY, XY], share: number): XY => [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share];

/** One row per sample. Empty fields where a file has no height. */
export function profileCsv(profile: Profile, line: [XY, XY], epsg: number | null): string {
  const crs = epsg ? `_epsg${epsg}` : "";
  const rows = [`distance_m,easting${crs},northing${crs},surface_m,ground_m`];
  const last = Math.max(profile.dsm?.length ?? 0, profile.dtm?.length ?? 0) - 1;
  for (let i = 0; i <= last; i++) {
    const [x, y] = along(line, last ? i / last : 0);
    rows.push([(i * profile.step).toFixed(3), x.toFixed(3), y.toFixed(3), profile.dsm?.[i]?.toFixed(3) ?? "", profile.dtm?.[i]?.toFixed(3) ?? ""].join(","));
  }
  return rows.join("\r\n") + "\r\n";
}
