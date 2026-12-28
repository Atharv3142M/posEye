import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { ApiError, apiBaseSync, errorText, fetchJson, type Job } from "../api";
import { comparisonRanges, type Range } from "../utils/height-range";
import type { MapData } from "../utils/map";
import Button from "../components/Button";
import RunningNotice from "../components/RunningNotice";
import { useRunningJobs } from "../hooks/useRunningJobs";
import { Legend } from "../components/MapView";

// Surface heights of two projects of one site, side by side, and the change between them. See Docs/MAP_VIEW.md, Site history.
type Area = { name: string; fillM3: number | null; cutM3: number | null; netM3: number | null; missing: number; areaM2: number | null };
type Compared = {
  crs: number | null;
  cellM: number;
  alignment: { offsetM: number[]; residualM: number; searchM: number; heightDifferenceM: number; tiltMPerM: number[]; heightCheck: "ok" | "check" };
  overlap: { left: number; right: number; bottom: number; top: number };
  overlapM2: number;
  missing: number;
  change: { thresholdM: number; fillM3: number | null; cutM3: number | null; netM3: number | null; volumes: "shown" | "withheld"; withheldReason: string | null; caution: string | null };
  validation: { name: string; status: "ok" | "check" | "withheld" | "not-checked"; detail: string }[];
  cells: { unknownM2: number; notMeasuredM2: number; indeterminateM2: number; raisedM2: number; loweredM2: number };
  provisional: boolean;
  areas: Area[];
};

const DEFAULT_THRESHOLD = 2; // measured on a repeat pair, see Docs/MAP_VIEW.md, Site history
const TILE = 256;

/** Lat is the project's north and lng its east, in metres, so that a tile of the file is a square of the map. */
function flatMap(element: HTMLElement, extent: { left: number; top: number }): L.Map {
  const crs = L.extend({}, L.CRS.Simple, { transformation: new L.Transformation(1, -extent.left, -1, extent.top) });
  return L.map(element, { crs, minZoom: -4, maxZoom: 8, attributionControl: false, zoomSnap: 0.25 });
}

/** Removes a map once: Leaflet throws if asked again. */
function drop(maps: Partial<Record<"earlier" | "later" | "change", L.Map>>, name: "earlier" | "later" | "change") {
  const map = maps[name];
  if (!map) return;
  delete maps[name];
  map.remove();
}

/** A new map in its own holder, so a removed map never leaves its container claimed by Leaflet. */
function mount(element: HTMLElement, extent: { left: number; top: number }): L.Map {
  const holder = document.createElement("div");
  holder.style.height = "100%";
  element.replaceChildren(holder);
  return flatMap(holder, extent);
}

/** Heights of one file, one tile of 256 pixels at a time, in the colours of the legend. */
function heightTiles(jobId: string, data: MapData, opacity: number, range: Range = data.heights): L.GridLayer {
  const area = data.heights.dsm;
  const layer = L.gridLayer({ tileSize: TILE, opacity, minZoom: -4, maxZoom: 8, noWrap: true, bounds: area ? L.latLngBounds([area.bottom, area.left], [area.top, area.right]) : undefined });
  // A tile is one request for the heights of its square, drawn in the legend's colours.
  return Object.assign(layer, {
    createTile(coords: L.Coords, done: L.DoneCallback) {
      const tile = document.createElement("img");
      const metres = TILE / 2 ** coords.z;
      const left = (area?.left ?? 0) + coords.x * metres;
      const top = (area?.top ?? 0) - coords.y * metres;
      const query = new URLSearchParams({ left: String(left), top: String(top), width: String(metres), height: String(metres), low: String(range.low), high: String(range.high), interval: "1" });
      tile.onload = () => done(undefined, tile);
      tile.onerror = () => done(new Error("tile"), tile);
      tile.src = `${apiBaseSync()}/jobs/${jobId}/map/heights/dsm/height?${query}`;
      return tile;
    },
  });
}

/** The colour range each surface is drawn with: shared by default, so one colour means one height. */
function colourRanges(maps: { earlier: MapData; later: MapData }, shared: boolean) {
  return comparisonRanges(maps.earlier.heights, maps.later.heights, shared);
}

/** The service answers a refusal as {"detail": "..."}; the sentence is what the person needs to read. */
function refusalText(body: string): string {
  try {
    return (JSON.parse(body) as { detail?: string }).detail ?? body;
  } catch {
    return body;
  }
}

function volumeText(value: number | null): string {
  return value == null ? "not known" : `${Math.round(value).toLocaleString()} m³`;
}

export default function Compare() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [names, setNames] = useState<Record<string, string>>({});
  const [others, setOthers] = useState<Job[]>([]);
  const [other, setOther] = useState("");
  const [threshold, setThreshold] = useState(DEFAULT_THRESHOLD);
  const [shown, setShown] = useState(DEFAULT_THRESHOLD);
  const [maps, setMaps] = useState<{ earlier: MapData; later: MapData } | null>(null);
  const [result, setResult] = useState<Compared | null>(null);
  const running = useRunningJobs();
  const [sharedRange, setSharedRange] = useState(true); // one colour range for both surfaces, so one colour means one height
  const [showUnchecked, setShowUnchecked] = useState(false); // volumes and the change map, even where the heights disagree
  const [refusal, setRefusal] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const boxes = useRef<Record<"earlier" | "later" | "change", HTMLDivElement | null>>({ earlier: null, later: null, change: null });
  const leaflet = useRef<Partial<Record<"earlier" | "later" | "change", L.Map>>>({});

  useEffect(() => {
    fetchJson<Job[]>("/jobs").then((all) => {
      setNames(Object.fromEntries(all.map((j) => [j.id, j.name])));
      const candidates = all.filter((j) => j.id !== id && j.isGeoreferenced && j.stage === "ready").sort((a, b) => a.createdAt.localeCompare(b.createdAt));
      setOthers(candidates);
      setOther((current) => current || candidates[0]?.id || "");
    }).catch((err) => setFailure(errorText(err)));
  }, [id]);

  useEffect(() => {
    if (!other) return;
    let live = true; // a slow response for a previous pair must not overwrite the current one
    setMaps(null);
    Promise.all([fetchJson<MapData>(`/jobs/${id}/map`), fetchJson<MapData>(`/jobs/${other}/map`)])
      .then(([earlier, later]) => { if (live) setMaps({ earlier, later }); })
      .catch((err) => { if (live) setFailure(errorText(err)); });
    return () => { live = false; };
  }, [id, other]);

  useEffect(() => {
    const timer = setTimeout(() => setShown(threshold), 300);
    return () => clearTimeout(timer);
  }, [threshold]);

  useEffect(() => {
    if (!other) return;
    let live = true; // only the newest request may write the result; older ones are dropped
    setRefusal(null);
    setFailure(null);
    fetchJson<Compared>(`/jobs/${id}/compare/${other}?threshold=${shown}&showUnchecked=${showUnchecked}`, { method: "POST" })
      .then((next) => { if (live) setResult(next); })
      .catch((err) => {
        if (!live) return;
        setResult(null);
        if (err instanceof ApiError && err.status === 409) setRefusal(refusalText(err.message));
        else setFailure(errorText(err));
      });
    return () => { live = false; };
  }, [id, other, shown, showUnchecked]);

  // Each map follows the others: a pan or zoom in one moves the rest, so one place stays in one place on every map.
  const follow = (name: keyof typeof leaflet.current, map: L.Map) => {
    map.on("moveend", () => {
      for (const [other2, mapOther] of Object.entries(leaflet.current)) {
        if (other2 !== name && mapOther) mapOther.setView(map.getCenter(), map.getZoom(), { animate: false });
      }
    });
  };

  // The two surfaces, drawn as they are in their own projects.
  useEffect(() => {
    if (!maps) return;
    for (const name of ["earlier", "later"] as const) {
      const element = boxes.current[name];
      const data = name === "earlier" ? maps.earlier : maps.later;
      const area = data.heights.dsm;
      if (!element || !area) continue;
      drop(leaflet.current, name);
      const map = mount(element, { left: area.left, top: area.top });
      heightTiles(name === "earlier" ? id : other, data, 1, colourRanges(maps, sharedRange)[name]).addTo(map);
      map.fitBounds(L.latLngBounds([area.bottom, area.left], [area.top, area.right]), { padding: [8, 8] });
      leaflet.current[name] = map;
      follow(name, map);
    }
    return () => { drop(leaflet.current, "earlier"); drop(leaflet.current, "later"); };
  }, [maps, id, other, sharedRange]);

  // The change between them, red and blue, over the overlap.
  useEffect(() => {
    if (!maps || !result) return;
    const element = boxes.current.change;
    if (!element) return;
    drop(leaflet.current, "change");
    const { overlap } = result;
    const map = mount(element, { left: overlap.left, top: overlap.top });
    heightTiles(other, maps.later, 0.35, colourRanges(maps, sharedRange).later).addTo(map);
    const bounds = L.latLngBounds([overlap.bottom, overlap.left], [overlap.top, overlap.right]);
    // The change map is withheld with the volumes when the two heights disagree in offset or tilt.
    if (!result.change.withheldReason) L.imageOverlay(`${apiBaseSync()}/jobs/${id}/compare/${other}/change.png?threshold=${shown}`, bounds, { interactive: false }).addTo(map);
    map.fitBounds(bounds, { padding: [8, 8] });
    leaflet.current.change = map;
    follow("change", map);
    return () => { drop(leaflet.current, "change"); };
  }, [maps, result, id, other, shown, sharedRange]);

  return (
    <main style={{ display: "flex", flexDirection: "column", gap: 12, padding: 16, height: "100vh", width: "100%", boxSizing: "border-box" }}>
      <header style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <Button variant="ghost" onClick={() => navigate(`/viewer/${id}`)}>Back to project</Button>
        <strong>Compare repeat flights</strong>
        <RunningNotice jobs={running} />
        <label>
          Later project{" "}
          <select value={other} onChange={(e) => setOther(e.target.value)} disabled={!others.length}>
            {others.map((j) => <option key={j.id} value={j.id}>{j.name}</option>)}
          </select>
        </label>
        <label>
          Change shown from{" "}
          <input type="range" min={0.1} max={5} step={0.1} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />{" "}
          <output>{threshold.toFixed(1)} m</output>
        </label>
        <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={sharedRange} onChange={(e) => setSharedRange(e.target.checked)} />
          Same colour range on both sides
        </label>
        <label style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={showUnchecked} onChange={(e) => setShowUnchecked(e.target.checked)} />
          Show volumes and the change map anyway
        </label>
        {result && (result.alignment.heightCheck === "check"
          ? <span>Line-up: sideways position checked. The heights differ by {result.alignment.heightDifferenceM.toFixed(2)} m on average and by {Math.round(Math.hypot(...result.alignment.tiltMPerM) * 1000)} mm per m of slope. Check these two projects before using a volume or the change map.</span>
          : <span>Line-up: {result.alignment.offsetM.every((v) => v === 0) ? "checked, no shift" : "shifted"}, the surfaces differ by {result.alignment.residualM.toFixed(2)} m rms</span>)}
      </header>

      {refusal && <p role="alert" style={{ color: "#8a1c1c", margin: 0 }}>These two flights cannot be compared. {refusal}</p>}
      {failure && <p role="alert" style={{ color: "#8a1c1c", margin: 0 }}>{failure}</p>}
      {!others.length && !failure && <p style={{ margin: 0 }}>Finish a second project of the same site to compare with. To try it, see scripts/history/make_test_projects.py.</p>}

      <section style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8, flex: 1, minHeight: 360 }}>
        <figure style={{ margin: 0, minHeight: 0, display: "flex", flexDirection: "column" }}><figcaption>Earlier: {names[id] ?? ""}</figcaption><div style={{ position: "relative", flex: 1, minHeight: 320 }}><div ref={(el) => { boxes.current.earlier = el; }} role="application" aria-label="Earlier map. Arrow keys move it, plus and minus zoom." style={{ position: "absolute", inset: 0, background: "#f4f4f2" }} />{maps?.earlier.heights.dsm && <Legend heights={{ ...maps.earlier.heights, ...colourRanges(maps, sharedRange).earlier }} layer="dsm" slope={false} />}</div></figure>
        <figure style={{ margin: 0, minHeight: 0, display: "flex", flexDirection: "column" }}><figcaption>Later: {names[other] ?? ""}</figcaption><div style={{ position: "relative", flex: 1, minHeight: 320 }}><div ref={(el) => { boxes.current.later = el; }} role="application" aria-label="Later map. Arrow keys move it, plus and minus zoom." style={{ position: "absolute", inset: 0, background: "#f4f4f2" }} />{maps?.later.heights.dsm && <Legend heights={{ ...maps.later.heights, ...colourRanges(maps, sharedRange).later }} layer="dsm" slope={false} />}</div></figure>
        <figure style={{ margin: 0, minHeight: 0, display: "flex", flexDirection: "column" }}><figcaption>Change: red rose and blue fell by {shown.toFixed(1)} m or more; grey moved less, so it is not known to have changed; amber is steep, rough or next to a gap, not measured; clear is unknown</figcaption><div ref={(el) => { boxes.current.change = el; }} role="application" aria-label="Change map. Arrow keys move it, plus and minus zoom." style={{ flex: 1, minHeight: 320, background: "#f4f4f2" }} /></figure>
      </section>

      <section aria-label="Volumes">
        {result && (
          <>
            {(() => {
              const measured = result.validation.find((c) => c.name === "steepRoughAndEdges");
              return measured && measured.status !== "ok" ? <p role="status" style={{ margin: 0 }}><strong>{Math.round((result.cells.notMeasuredM2 / result.overlapM2) * 100)}% not measured:</strong> {measured.detail}</p> : null;
            })()}
            {result.provisional && <p role="status" style={{ margin: 0 }}><strong>Provisional.</strong> Ground that should not change is still over the threshold in places, so these changes are not yet trusted.</p>}
            {result.change.caution && <p role="status" style={{ margin: 0 }}>Caution: {result.change.caution}</p>}
            {result.change.withheldReason ? (
              <p style={{ margin: 0 }}>Volumes withheld. {result.change.withheldReason}{result.alignment.heightCheck === "check" && result.missing <= 0.01 ? " Tick “Show volumes and the change map anyway” to see them." : ""}</p>
            ) : (
              <p style={{ margin: 0 }}>
                Whole overlap, {Math.round(result.overlapM2).toLocaleString()} m²: fill {volumeText(result.change.fillM3)}, cut {volumeText(result.change.cutM3)}, net {volumeText(result.change.netM3)}.
                Height changes under {result.change.thresholdM.toFixed(1)} m are not counted. Water and vegetation can differ from one run to the next by more than that, so read the change over them with care.
              </p>
            )}
            {result && (
              <details>
                <summary>Checks and evidence</summary>
                <ul>
                  {result.validation.map((c) => <li key={c.name}>{c.name}: {c.status}. {c.detail}</li>)}
                </ul>
                <p style={{ margin: "4px 0" }}>
                  Indeterminate {Math.round(result.cells.indeterminateM2).toLocaleString()} m², not measured {Math.round(result.cells.notMeasuredM2).toLocaleString()} m², unknown {Math.round(result.cells.unknownM2).toLocaleString()} m².
                </p>
                {result.change.volumes === "shown" && (
                  <a href={`${apiBaseSync()}/jobs/${id}/compare/${other}/change.tif?threshold=${shown}${showUnchecked ? "&showUnchecked=true" : ""}`} download>Download change GeoTIFF</a>
                )}
              </details>
            )}
            {result.areas.length > 0 && (
              <table>
                <thead><tr><th>Area</th><th>Fill</th><th>Cut</th><th>Net</th></tr></thead>
                <tbody>
                  {result.areas.map((a) => (
                    <tr key={a.name}><td>{a.name}</td><td>{volumeText(a.fillM3)}</td><td>{volumeText(a.cutM3)}</td><td>{volumeText(a.netM3)}</td></tr>
                  ))}
                </tbody>
              </table>
            )}
          </>
        )}
      </section>
    </main>
  );
}
