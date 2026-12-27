import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { ApiError, apiBaseSync, errorText, fetchJson, type Job } from "../api";
import type { MapData } from "../utils/map";
import Button from "../components/Button";

// Surface heights of two projects of one site, side by side, and the change between them. See Docs/MAP_VIEW.md, Site history.
type Area = { name: string; fillM3: number | null; cutM3: number | null; netM3: number | null; missing: number; areaM2: number | null };
type Compared = {
  crs: number | null;
  cellM: number;
  alignment: { offsetM: number[]; residualM: number; searchM: number };
  overlap: { left: number; right: number; bottom: number; top: number };
  overlapM2: number;
  missing: number;
  change: { thresholdM: number; fillM3: number | null; cutM3: number | null; netM3: number | null; noiseM3: number | null };
  areas: Area[];
};

const DEFAULT_THRESHOLD = 0.14;
const TILE = 256;

/** Lat is the project's north and lng its east, in metres, so that a tile of the file is a square of the map. */
function flatMap(element: HTMLElement, extent: { left: number; top: number }): L.Map {
  const crs = L.extend({}, L.CRS.Simple, { transformation: new L.Transformation(1, -extent.left, -1, extent.top) });
  return L.map(element, { crs, minZoom: -4, maxZoom: 8, attributionControl: false, zoomSnap: 0.25 });
}

/** Heights of one file, one tile of 256 pixels at a time, in the colours of the legend. */
function heightTiles(jobId: string, data: MapData, opacity: number): L.GridLayer {
  const area = data.heights.dsm;
  const layer = L.gridLayer({ tileSize: TILE, opacity, minZoom: -4, maxZoom: 8, noWrap: true, bounds: area ? L.latLngBounds([area.bottom, area.left], [area.top, area.right]) : undefined });
  layer.createTile = (coords: L.Coords, done: L.DoneCallback) => {
    const tile = document.createElement("img");
    const metres = TILE / 2 ** coords.z;
    const left = (area?.left ?? 0) + coords.x * metres;
    const top = (area?.top ?? 0) - coords.y * metres;
    const query = new URLSearchParams({ left: String(left), top: String(top), width: String(metres), height: String(metres), low: String(data.heights.low), high: String(data.heights.high), interval: "1" });
    tile.onload = () => done(undefined, tile);
    tile.onerror = () => done(new Error("tile"), tile);
    tile.src = `${apiBaseSync()}/jobs/${jobId}/map/heights/dsm/height?${query}`;
    return tile;
  };
  return layer;
}

function volumeText(value: number | null): string {
  return value == null ? "not known" : `${Math.round(value).toLocaleString()} m³`;
}

export default function Compare() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [other, setOther] = useState("");
  const [threshold, setThreshold] = useState(DEFAULT_THRESHOLD);
  const [shown, setShown] = useState(DEFAULT_THRESHOLD);
  const [maps, setMaps] = useState<{ earlier: MapData; later: MapData } | null>(null);
  const [result, setResult] = useState<Compared | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const boxes = useRef<Record<"earlier" | "later" | "change", HTMLDivElement | null>>({ earlier: null, later: null, change: null });
  const leaflet = useRef<Partial<Record<"earlier" | "later" | "change", L.Map>>>({});

  useEffect(() => {
    fetchJson<Job[]>("/jobs").then((all) => {
      const others = all.filter((j) => j.id !== id && j.isGeoreferenced && j.stage === "ready");
      setJobs(others);
      setOther((current) => current || others[0]?.id || "");
    }).catch((err) => setFailure(errorText(err)));
  }, [id]);

  useEffect(() => {
    if (!other) return;
    setMaps(null);
    Promise.all([fetchJson<MapData>(`/jobs/${id}/map`), fetchJson<MapData>(`/jobs/${other}/map`)])
      .then(([earlier, later]) => setMaps({ earlier, later }))
      .catch((err) => setFailure(errorText(err)));
  }, [id, other]);

  useEffect(() => {
    const timer = setTimeout(() => setShown(threshold), 300);
    return () => clearTimeout(timer);
  }, [threshold]);

  useEffect(() => {
    if (!other) return;
    setRefusal(null);
    setFailure(null);
    fetchJson<Compared>(`/jobs/${id}/compare/${other}?threshold=${shown}`, { method: "POST" })
      .then(setResult)
      .catch((err) => {
        setResult(null);
        if (err instanceof ApiError && err.status === 409) setRefusal(err.message);
        else setFailure(errorText(err));
      });
  }, [id, other, shown]);

  useEffect(() => {
    if (!maps || !result) return;
    const names = ["earlier", "later", "change"] as const;
    const extent = { left: result.overlap.left, top: result.overlap.top };
    const areaOf = maps.earlier.heights.dsm;
    const bounds = L.latLngBounds([result.overlap.bottom, result.overlap.left], [result.overlap.top, result.overlap.right]);
    const made = names.map((name) => {
      const element = boxes.current[name];
      if (!element) return null;
      element.innerHTML = "";
      const map = flatMap(element, extent);
      leaflet.current[name]?.remove();
      leaflet.current[name] = map;
      if (name === "change") {
        heightTiles(other, maps.later, 0.35).addTo(map);
        L.imageOverlay(`${apiBaseSync()}/jobs/${id}/compare/${other}/change.png?threshold=${shown}`, bounds, { interactive: false }).addTo(map);
      } else {
        heightTiles(name === "earlier" ? id : other, name === "earlier" ? maps.earlier : maps.later, 1).addTo(map);
      }
      map.fitBounds(bounds, { padding: [8, 8] });
      return map;
    });
    // Panning or zooming one moves the others too, so the same place stays in the same place on all three.
    const pairs = names.map((name, i) => [name, made[i]] as const).filter((pair): pair is readonly [typeof names[number], L.Map] => Boolean(pair[1]));
    const handlers = pairs.map(([name, map]) => {
      const follow = () => pairs.forEach(([other2, mapOther]) => { if (other2 !== name) mapOther.setView(map.getCenter(), map.getZoom(), { animate: false }); });
      map.on("moveend", follow);
      return () => map.off("moveend", follow);
    });
    void areaOf;
    return () => handlers.forEach((off) => off());
  }, [maps, result, id, other, shown]);

  const later = jobs.find((j) => j.id === other);

  return (
    <main className="compare-page" style={{ display: "grid", gap: 12, padding: 16, height: "100vh", boxSizing: "border-box", gridTemplateRows: "auto auto 1fr auto" }}>
      <header style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <Button variant="ghost" onClick={() => navigate(`/viewer/${id}`)}>Back to project</Button>
        <strong>Compare repeat flights</strong>
        <label>
          Later project{" "}
          <select value={other} onChange={(e) => setOther(e.target.value)} disabled={!jobs.length}>
            {jobs.map((j) => <option key={j.id} value={j.id}>{j.name}</option>)}
          </select>
        </label>
        <label>
          Change shown from{" "}
          <input type="range" min={0.05} max={1} step={0.01} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />{" "}
          <output>{threshold.toFixed(2)} m</output>
        </label>
        {result && <span>Line-up: {result.alignment.offsetM.every((v) => v === 0) ? "checked, no shift" : "shifted"} (residual {result.alignment.residualM.toFixed(2)} m)</span>}
      </header>

      {refusal && <p role="alert" style={{ color: "#8a1c1c" }}>These two flights cannot be compared: {refusal}</p>}
      {failure && <p role="alert" style={{ color: "#8a1c1c" }}>{failure}</p>}
      {!jobs.length && !failure && <p>Finish a second project of the same site to compare with. Test projects: see scripts/history/make_test_projects.py.</p>}

      <section style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 8, minHeight: 0 }}>
        <figure style={{ margin: 0, minHeight: 0 }}><figcaption>Earlier: {/* name */}<strong>{maps ? "" : "loading"}</strong></figcaption><div ref={(el) => { boxes.current.earlier = el; }} style={{ height: "100%", minHeight: 300, background: "#f4f4f2" }} /></figure>
        <figure style={{ margin: 0, minHeight: 0 }}><figcaption>Later: {later?.name ?? ""}</figcaption><div ref={(el) => { boxes.current.later = el; }} style={{ height: "100%", minHeight: 300, background: "#f4f4f2" }} /></figure>
        <figure style={{ margin: 0, minHeight: 0 }}><figcaption>Change, red rose, blue fell, clear under {shown.toFixed(2)} m</figcaption><div ref={(el) => { boxes.current.change = el; }} style={{ height: "100%", minHeight: 300, background: "#f4f4f2" }} /></figure>
      </section>

      <section aria-label="Volumes">
        {result && (
          <>
            <p>
              Whole overlap, {Math.round(result.overlapM2).toLocaleString()} m²: fill {volumeText(result.change.fillM3)}, cut {volumeText(result.change.cutM3)}, net {volumeText(result.change.netM3)}.
              Changes under {result.change.thresholdM.toFixed(2)} m are not counted; up to {volumeText(result.change.noiseM3)} could hide below that.
            </p>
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
