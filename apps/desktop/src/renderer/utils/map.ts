export type XY = [number, number];

export type MapFrame = { name: string; timeS: number | null; gps: XY | null; solved: XY | null; offsetM: number | null };

export type MapData = {
  crs: { name: string | null; epsg: number | null; unit: string; unitToMetre: number; trueNorthDeg: number; gpsDatum: boolean };
  orthophoto: { width: number; height: number; pixelWidth: number; pixelHeight: number; left: number; top: number; tileSize: number; levels: number } | null;
  orthophotoProblem: string | null;
  track: XY[][];
  frames: MapFrame[];
  offsets: { count: number; medianM: number; maxM: number } | null;
};

/** Where a frame is drawn: where the engine placed its camera, else the drone's own GPS. */
export const framePosition = (frame: MapFrame): XY | null => frame.solved ?? frame.gps;

/** Corners [[minX, minY], [maxX, maxY]] around everything the map draws. */
export function mapExtent(data: MapData): [XY, XY] {
  const points: XY[] = data.track.flat();
  for (const f of data.frames) for (const p of [f.gps, f.solved]) if (p) points.push(p);
  const o = data.orthophoto;
  if (o) points.push([o.left, o.top], [o.left + o.width * o.pixelWidth, o.top - o.height * o.pixelHeight]);
  const lo: XY = [Infinity, Infinity], hi: XY = [-Infinity, -Infinity];
  for (const [x, y] of points) {
    lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y);
    hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y);
  }
  return [lo, hi];
}

/** Name of the frame `step` places from the current one, among those that can be drawn; wraps at both ends. */
export function stepFrame(frames: MapFrame[], current: string | null, step: 1 | -1): string | null {
  const shown = frames.filter(framePosition);
  if (!shown.length) return null;
  const at = shown.findIndex((f) => f.name === current);
  if (at < 0) return shown[step > 0 ? 0 : shown.length - 1].name;
  return shown[(at + step + shown.length) % shown.length].name;
}

const unitName = (unit: string) => (/^met(re|er)$/i.test(unit) ? "m" : unit);

export const formatPosition = ([x, y]: XY, unit: string) => `E\u00a0${x.toFixed(2)}, N\u00a0${y.toFixed(2)}\u00a0${unitName(unit)}`;

export function formatPixelSize(size: number, unit: string, unitToMetre: number): string {
  const m = size * unitToMetre;
  return unitName(unit) === "m" ? (m < 1 ? `${(m * 100).toFixed(1)} cm` : `${m.toFixed(2)} m`) : `${size.toFixed(3)} ${unit}`;
}

/** Where true north lies from the top of the map. */
export function northStatement(deg: number): string {
  if (Math.abs(deg) < 0.05) return "Up is grid north, which is also true north here.";
  return `Up is grid north. True north is ${Math.abs(deg).toFixed(1)}° ${deg > 0 ? "clockwise" : "anticlockwise"} from it.`;
}
