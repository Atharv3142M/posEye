import type { HeightLayer, XY } from "./map";
import type { Profile } from "./profile";

/** What can be drawn on the map and kept with the project. */
export type Kind = "note" | "line" | "area";
type Over<Key extends string> = Partial<Record<HeightLayer, (Record<Key, number | null> & { missing?: number }) | null>>;
/** All in metres. Over a height file, a value is null when more than 1% of the drawing has no heights. */
export type Measured = { lengthM?: number; areaM2?: number; perimeterM?: number } & Over<"heightM" | "lengthM" | "areaM2">;
/** A volume between a surface and a base inside an area. Cubic metres; null where more than 1% of the area has no heights. */
export type Volume = {
  surface: "dsm" | "dtm";
  base: string | { heightM: number }; // the other layer's name, or a level plane
  fillM3: number | null; cutM3: number | null; netM3: number | null; areaM2: number | null;
  missing: number; toleranceM3: number | null; uncertaintyM3: number | null; squareM: number; savedAt?: string;
};
/** The kinds of number the quality report can withhold. */
export type WithheldKind = "distance" | "area" | "volume";
export type Drawing = { id: string; type: Kind; name: string; note: string; points: XY[]; measured: Measured; volume?: Volume | null; withheld?: WithheldKind[]; createdAt: string; updatedAt: string };
export type Measurement = { measured: Measured; profile: Profile | null };

export const FEWEST: Record<Kind, number> = { note: 1, line: 2, area: 3 };
export const EXPORTS = [
  { label: "GeoPackage", ext: "gpkg", hint: "For QGIS and other GIS programs, in the project's own coordinates" },
  { label: "GeoJSON", ext: "geojson", hint: "For web maps, in longitude and latitude" },
  { label: "CSV", ext: "csv", hint: "For spreadsheets" },
] as const;

const digits = (value: number, decimals: number) => value.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
export const formatLength = (m: number) => (m < 10_000 ? `${digits(m, 2)} m` : `${digits(m / 1000, 3)} km`);
export const formatArea = (m2: number) => (m2 < 10_000 ? `${digits(m2, 2)} m²` : `${digits(m2 / 10_000, 4)} ha`);

/** Whether a drawing's own numbers (its length or area) are withheld. A withheld volume is checked separately. */
export const isWithheld = (type: Kind, withheld: WithheldKind[] | undefined) =>
  (type === "line" && Boolean(withheld?.includes("distance"))) || (type === "area" && Boolean(withheld?.includes("area")));

/** The one number shown beside a drawing's name. */
export const headline = ({ type, measured: m, withheld }: Pick<Drawing, "type" | "measured" | "withheld">) =>
  isWithheld(type, withheld) ? "Withheld" : type === "line" ? formatLength(m.lengthM!) : type === "area" ? formatArea(m.areaM2!) : "";

/** Every number of a drawing with its label. Nothing for a withheld length or area. */
export function measuredRows(type: Kind, m: Measured, withheld?: WithheldKind[]): [string, string][] {
  const rows: [string, string][] = [];
  if (isWithheld(type, withheld)) return rows;
  if (type === "line") rows.push(["Length", formatLength(m.lengthM!)]);
  if (type === "area") rows.push(["Area", formatArea(m.areaM2!)], ["Perimeter", formatLength(m.perimeterM!)]);
  for (const [layer, name] of [["dsm", "surface"], ["dtm", "ground"]] as const) {
    const over = m[layer];
    if (!over) continue;
    if (type === "note") { rows.push([name === "surface" ? "Surface" : "Ground", over.heightM == null ? "No height here" : `${over.heightM.toFixed(2)} m`]); continue; }
    const value = type === "line" ? over.lengthM : over.areaM2;
    rows.push([`Along the ${name}`, value != null ? (type === "line" ? formatLength : formatArea)(value)
      : `Not known: ${Math.max(1, Math.round((over.missing ?? 1) * 100))}% has no heights`]);
  }
  return rows;
}

export const formatVolume = (m3: number) => `${m3.toLocaleString("en-US", { maximumFractionDigits: 1 })} m³`;
