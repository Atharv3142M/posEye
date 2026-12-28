export type XY = [number, number];

export type MapFrame = {
  name: string; timeS: number | null; gps: XY | null; solved: XY | null; offsetM: number | null;
  height: number | null; headingDeg: number | null; pitchDeg: number | null; // of the camera the engine placed
};

export type MapData = {
  crs: { name: string | null; epsg: number | null; unit: string; unitToMetre: number; trueNorthDeg: number; gpsDatum: boolean };
  orthophoto: { width: number; height: number; pixelWidth: number; pixelHeight: number; left: number; top: number; tileSize: number; levels: number } | null;
  orthophotoProblem: string | null;
  heightAgreement?: { status: "ok" | "warn" | "unknown"; message: string | null; reason?: string } | null; // solved cameras against GPS altitude
  modelOffset: XY | null; // what the engine subtracted from the 3D model's coordinates
  track: XY[][];
  frames: MapFrame[];
  offsets: { count: number; medianM: number; maxM: number } | null;
  heights: Heights;
};

/** A height file of the engine: the surface with trees and buildings (DSM), or the ground alone (DTM). */
export type HeightLayer = "dsm" | "dtm";
export type HeightArea = { cell: number; left: number; bottom: number; right: number; top: number };
/** Always in metres. `low` to `high` is the range of the colours, the same for both files. */
export type Heights = Record<HeightLayer, HeightArea | null> & {
  problems: Partial<Record<HeightLayer, string>>;
  colors: string[];
  slopeColors: string[];
  slopeTop: number; // degrees that get the last colour
  smoothM: number; // slope and contours use the average height of squares this wide
  low: number; high: number;
  droneAltitude: boolean | null; // null when the project does not say
};
export type PlaceHeights = Record<HeightLayer, { height: number | null; slopeDeg: number | null } | null>;

/** What is selected on the map and in the 3D view alike: a frame, or a place on the ground. */
export type Selection = { frame: string } | { at: XY; height?: number };

/** Where the 3D view goes. With a direction it looks from there, without one it looks at the place. */
export type ViewTarget = { at: XY; height?: number; headingDeg?: number; pitchDeg?: number };

/** Where a frame is drawn: where the engine placed its camera, else the drone's own GPS. */
export const framePosition = (frame: MapFrame): XY | null => frame.solved ?? frame.gps;

/** Corners [[minX, minY], [maxX, maxY]] around everything the map draws. */
export function mapExtent(data: MapData): [XY, XY] {
  const points: XY[] = data.track.flat();
  for (const f of data.frames) for (const p of [f.gps, f.solved]) if (p) points.push(p);
  const o = data.orthophoto;
  if (o) points.push([o.left, o.top], [o.left + o.width * o.pixelWidth, o.top - o.height * o.pixelHeight]);
  for (const h of [data.heights.dsm, data.heights.dtm]) if (h) points.push([h.left, h.top], [h.right, h.bottom]);
  const lo: XY = [Infinity, Infinity], hi: XY = [-Infinity, -Infinity];
  for (const [x, y] of points) {
    lo[0] = Math.min(lo[0], x); lo[1] = Math.min(lo[1], y);
    hi[0] = Math.max(hi[0], x); hi[1] = Math.max(hi[1], y);
  }
  return [lo, hi];
}

/** Which height file the contour lines follow: the one on show, else the ground, else the surface. */
export const contourLayer = (heights: Heights, picture: string): HeightLayer | null =>
  (picture === "dsm" || picture === "dtm") && heights[picture] ? picture : heights.dtm ? "dtm" : heights.dsm ? "dsm" : null;

/** The finest zoom at which a height file still has a cell for every pixel; beyond it, the picture is only enlarged. */
export const heightZoom = (levels: number, pixelWidth: number, cell: number) => Math.floor(levels - Math.log2(cell / pixelWidth) + 0.1);

/** What the zero of the heights rests on. */
export function heightStatement(heights: Heights, control: boolean): string {
  if (control) return "Heights follow the ground control points and the height system those were measured in.";
  if (heights.droneAltitude) return "Heights rest on the altitude the drone recorded. It does not name its height system and can be off by tens of metres. Compare heights within this project, not with other maps.";
  if (heights.droneAltitude === false) return "The drone recorded no real altitude, so these are not elevations. Only the difference between two places means something.";
  return "It is not recorded what these heights are measured from. Rely only on the difference between two places.";
}

/** Where the 3D view goes for a selection: into the camera the engine placed, else to the ground at the drone's own GPS. */
export function viewTarget(frames: MapFrame[], selection: Selection): ViewTarget | null {
  if ("at" in selection) return selection;
  const frame = frames.find((f) => f.name === selection.frame);
  const at = frame && framePosition(frame);
  if (!frame || !at) return null;
  const { height, headingDeg, pitchDeg } = frame;
  return height != null && headingDeg != null && pitchDeg != null ? { at, height, headingDeg, pitchDeg } : { at };
}

/** What to add to the model's coordinates to get the project's. Null unless that puts the model's centre on the map. */
export function modelShift(data: MapData, centre: XY): XY | null {
  const [lo, hi] = mapExtent(data);
  // Some engines store the offset inside the model file, and then nothing is missing.
  const candidates: XY[] = [...(data.modelOffset ? [data.modelOffset] : []), [0, 0]];
  return candidates.find(([dx, dy]) => centre[0] + dx >= lo[0] && centre[0] + dx <= hi[0] && centre[1] + dy >= lo[1] && centre[1] + dy <= hi[1]) ?? null;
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

export const formatDirection = (headingDeg: number, pitchDeg: number) =>
  `${Math.round(headingDeg) % 360}° from grid north, ${Math.abs(pitchDeg).toFixed(0)}° ${pitchDeg > 0 ? "up" : "down"}`;

/** Where true north lies from the top of the map. */
export function northStatement(deg: number): string {
  if (Math.abs(deg) < 0.05) return "Up is grid north, which is also true north here.";
  return `Up is grid north. True north is ${Math.abs(deg).toFixed(1)}° ${deg > 0 ? "clockwise" : "anticlockwise"} from it.`;
}

/** True when a point lies outside every height file of the project, so a volume over it cannot be known. */
export function outsideHeights(points: XY[], heights: Heights): boolean {
  const areas = [heights.dsm, heights.dtm].filter((a): a is HeightArea => a != null);
  if (areas.length === 0) return false;
  return points.some(([x, y]) => !areas.some((a) => x >= a.left && x <= a.right && y >= a.bottom && y <= a.top));
}

/** The project's coordinate system as one short label, shown on the map so its units and system stay visible. */
export function crsLabel(crs: { name: string | null; epsg: number | null; unit: string }): string {
  const system = crs.epsg ? `EPSG:${crs.epsg}` : crs.name || "unnamed system";
  return `${system}, ${unitName(crs.unit)}`;
}
