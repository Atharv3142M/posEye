import type { XY } from "./map";

/** The stored heights along a line on the map, and how far along it each of them lies, in metres. */
export type Profile = { length: number; distance: number[]; dsm: (number | null)[] | null; dtm: (number | null)[] | null };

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

/** The place that lies this share of the whole length along a line. */
export function along(line: XY[], share: number): XY {
  const legs = line.slice(1).map((p, i) => Math.hypot(p[0] - line[i][0], p[1] - line[i][1]));
  let left = share * legs.reduce((sum, leg) => sum + leg, 0);
  const i = Math.max(0, legs.findIndex((leg, at) => at === legs.length - 1 || left <= leg || ((left -= leg), false)));
  const [a, b] = [line[i], line[i + 1]], part = Math.min(1, left / legs[i]);
  return [a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part];
}

/** The sample nearest to a place `at` metres along the line. */
export function nearestSample(distance: number[], at: number): number {
  let lo = 0, hi = distance.length - 1;
  while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (distance[mid] <= at) lo = mid; else hi = mid; }
  return at - distance[lo] <= distance[hi] - at ? lo : hi;
}

/** One row per sample. Empty fields where a file has no height. */
export function profileCsv(profile: Profile, line: XY[], epsg: number | null): string {
  const crs = epsg ? `_epsg${epsg}` : "";
  const rows = [`distance_m,easting${crs},northing${crs},surface_m,ground_m`];
  profile.distance.forEach((d, i) => {
    const [x, y] = along(line, d / profile.length);
    rows.push([d.toFixed(3), x.toFixed(3), y.toFixed(3), profile.dsm?.[i]?.toFixed(3) ?? "", profile.dtm?.[i]?.toFixed(3) ?? ""].join(","));
  });
  return rows.join("\r\n") + "\r\n";
}
