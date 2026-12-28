import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { apiBaseSync, apiTokenSync } from "../api";
import { formatPosition, contourLayer, framePosition, heightZoom, mapExtent, outsideHeights, viewTarget, type HeightLayer, type Heights, type MapData, type Selection, type XY } from "../utils/map";
import type { Drawing, Kind } from "../utils/measure";
import Button from "./Button";

export type MapPicture = "ortho" | HeightLayer | "none";
export type MapLayers = { picture: MapPicture; slope: boolean; shaded: boolean; contours: boolean; interval: number; track: boolean; frames: boolean; offsets: boolean; drawings: boolean };

const latLng = ([x, y]: XY) => L.latLng(y, x);

/** Flat map in the project's own coordinates: at zoom `levels` one orthophoto pixel is one screen pixel, and nothing is reprojected. */
function projectCrs(data: MapData): { crs: L.CRS; levels: number; left: number; top: number; pixelWidth: number; pixelHeight: number } {
  const size = 0.05 / data.crs.unitToMetre;
  const [lo, hi] = mapExtent(data);
  const { left, top, pixelWidth, pixelHeight, levels } = data.orthophoto ?? { left: lo[0], top: hi[1], pixelWidth: size, pixelHeight: size, levels: 5 };
  const crs = L.extend({}, L.CRS.Simple, {
    transformation: new L.Transformation(1 / pixelWidth, -left / pixelWidth, -1 / pixelHeight, top / pixelHeight),
    scale: (zoom: number) => 2 ** (zoom - levels),
    zoom: (scale: number) => Math.log2(scale) + levels,
    distance: (a: L.LatLng, b: L.LatLng) => Math.hypot(a.lng - b.lng, a.lat - b.lat) * data.crs.unitToMetre, // for the scale bar
  });
  return { crs, levels, left, top, pixelWidth, pixelHeight };
}

/** Heights below and above the range take the colours at its ends. */
export function Legend({ heights: { colors, low, high, slopeColors, slopeTop, smoothM }, layer, slope }: { heights: Heights; layer: HeightLayer; slope: boolean }) {
  const of = layer === "dsm" ? "Surface" : "Ground";
  if (slope) return (
    <div className="legend" role="img" aria-label={`Colours run from level, pale, to ${slopeTop} degrees or steeper, dark brown.`}>
      <strong>{of} slope over {smoothM} m</strong>
      <i style={{ background: `linear-gradient(to right, ${slopeColors.join(", ")})` }} />
      <span>0°</span><span>≥ {slopeTop}°</span>
    </div>
  );
  return (
    <div className="legend" role="img" aria-label={`Colours run from ${low.toFixed(1)} m, dark violet, to ${high.toFixed(1)} m, yellow.`}>
      <strong>{of} height</strong>
      <i style={{ background: `linear-gradient(to right, ${colors.join(", ")})` }} />
      <span>≤ {low.toFixed(1)} m</span><span>≥ {high.toFixed(1)} m</span>
    </div>
  );
}

/** A and B, the ends of the elevation profile below the map. */
function lineEnds(at: L.LatLng[], group: L.LayerGroup) {
  [at[0], ...(at.length > 1 ? [at[at.length - 1]] : [])].forEach((end, i) =>
    L.marker(end, { interactive: false, keyboard: false, icon: L.divIcon({ className: "line-end", html: "AB"[i], iconSize: [20, 20] }) }).addTo(group));
}

type Props = {
  jobId: string;
  data: MapData;
  layers: MapLayers;
  selected: Selection | null;
  fitKey: number;
  items: Drawing[];
  open: Drawing | null;
  tool: Kind | null; // what the pointer draws; without one it selects
  points: XY[]; // of the drawing that is not finished
  mark: XY | null;
  onSelect: (selection: Selection) => void;
  onPoint: (at: XY) => void;
  onFinish: () => void;
  onOpen: (id: string) => void;
  onCoords: (text: string) => void;
};

export default function MapView({ jobId, data, layers, selected, fitKey, items, open, tool, points, mark, onSelect, onPoint, onFinish, onOpen, onCoords }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<L.Map | null>(null);
  const [far, setFar] = useState(true); // frames are drawn small while they would hide the path
  const [tileError, setTileError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  /** Names the failed tile and the status the server answered, so the warning says what went wrong. */
  const reportTileError = (name: string, e: L.TileErrorEvent) => {
    const url = (e.tile as HTMLImageElement).src;
    console.warn(`Map ${name} tile failed: ${url}`);
    const token = apiTokenSync();
    void fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
      .then((res) => setTileError(`The ${name} tile answered HTTP ${res.status}.`))
      .catch(() => setTileError(`The ${name} tile could not be reached.`));
  };
  const click = useRef<(selection: Selection, e: L.LeafletMouseEvent) => void>(() => {});
  const finish = useRef(onFinish);
  finish.current = () => { if (tool) onFinish(); };
  click.current = (selection, { latlng, originalEvent }) => {
    if (!tool) onSelect(selection);
    // The second click of a double-click ends the drawing and is not another point.
    else if (!(originalEvent.detail > 1)) onPoint([latlng.lng, latlng.lat]);
  };

  useEffect(() => {
    const { crs, levels } = projectCrs(data);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const made = L.map(box.current!, {
      crs, minZoom: -6, maxZoom: levels + 4, zoomSnap: 0.25, zoomDelta: 1, attributionControl: false, zoomControl: false, preferCanvas: true, doubleClickZoom: false,
      zoomAnimation: !still, fadeAnimation: !still, inertia: !still,
    });
    L.control.zoom({ position: "bottomright" }).addTo(made);
    L.control.scale({ position: "bottomleft", imperial: false, maxWidth: 140 }).addTo(made);
    made.on("mousemove", (e: L.LeafletMouseEvent) => onCoords(formatPosition([e.latlng.lng, e.latlng.lat], data.crs.unit)));
    made.on("click", (e: L.LeafletMouseEvent) => click.current({ at: [e.latlng.lng, e.latlng.lat] }, e));
    made.on("dblclick", () => finish.current());
    made.on("mouseout", () => onCoords("—"));
    made.on("zoomend", () => setFar(made.getZoom() < levels - 2));
    const resize = new ResizeObserver(() => made.invalidateSize({ pan: false }));
    resize.observe(box.current!);
    setMap(made);
    return () => { resize.disconnect(); made.remove(); setMap(null); };
  }, [data, onCoords]);

  useEffect(() => {
    if (!map) return;
    const [lo, hi] = mapExtent(data);
    map.fitBounds(L.latLngBounds(latLng(lo), latLng(hi)), { padding: [28, 28], maxZoom: projectCrs(data).levels, animate: false });
  }, [map, data, fitKey]);

  useEffect(() => {
    const o = data.orthophoto;
    if (!map || !o || layers.picture !== "ortho") return;
    // On a scaled display, draw each tile at half size and take the next finer level, so the picture stays sharp.
    const finer = window.devicePixelRatio > 1 ? 1 : 0;
    const layer = L.tileLayer("", {
      tileSize: o.tileSize / 2 ** finer, minZoom: -6, minNativeZoom: -finer, maxNativeZoom: o.levels - finer, maxZoom: o.levels + 4, noWrap: true,
      bounds: L.latLngBounds(latLng([o.left, o.top - o.height * o.pixelHeight]), latLng([o.left + o.width * o.pixelWidth, o.top])),
    });
    layer.getTileUrl = ({ x, y, z }: L.Coords) => `${apiBaseSync()}/jobs/${jobId}/map/tiles/${o.levels - finer - z}/${x}/${y}`;
    layer.on("tileerror", (e) => reportTileError("picture", e));
    layer.addTo(map);
    return () => { layer.remove(); };
  }, [map, data, jobId, layers.picture, attempt]);

  useEffect(() => setTileError(null), [layers.picture, layers.contours]);

  useEffect(() => {
    const { picture, slope, shaded, contours, interval } = layers;
    if (!map) return;
    const { levels, left, top, pixelWidth, pixelHeight } = projectCrs(data);
    const finer = window.devicePixelRatio > 1 ? 1 : 0;
    const size = 256 / 2 ** finer;
    const shown: L.TileLayer[] = [];
    const show = (file: HeightLayer, style: string, above: boolean) => {
      const area = data.heights[file];
      if (!area) return;
      const layer = L.tileLayer("", {
        tileSize: size, minZoom: -6, maxNativeZoom: above ? levels + 4 : heightZoom(levels, pixelWidth, area.cell) - finer, maxZoom: levels + 4, noWrap: true, zIndex: above ? 2 : 1,
        bounds: L.latLngBounds(latLng([area.left, area.bottom]), latLng([area.right, area.top])),
      });
      layer.getTileUrl = ({ x, y, z }: L.Coords) => {
        const width = size * 2 ** (levels - z) * pixelWidth, height = size * 2 ** (levels - z) * pixelHeight;
        const query = new URLSearchParams(Object.entries({ left: left + x * width, top: top - y * height, width, height, low: data.heights.low, high: data.heights.high, interval }).map(([k, v]) => [k, String(v)]));
        return `${apiBaseSync()}/jobs/${jobId}/map/heights/${file}/${style}?${query}`;
      };
      layer.on("tileerror", (e) => reportTileError(file === "dsm" || file === "dtm" ? (above ? "contour" : file.toUpperCase()) : "height", e));
      shown.push(layer.addTo(map));
    };
    if (picture === "dsm" || picture === "dtm") show(picture, slope ? "slope" : shaded ? "shaded" : "height", false);
    const lines = contours && contourLayer(data.heights, picture);
    if (lines) show(lines, "contours", true);
    return () => shown.forEach((layer) => layer.remove());
  }, [map, data, jobId, layers.picture, layers.slope, layers.shaded, layers.contours, layers.interval, attempt]);

  useEffect(() => {
    if (!map || !points.length) return;
    const at = points.map(latLng), group = L.layerGroup();
    for (const [color, weight] of [["#ffffff", 6], ["#f56a1d", 3]] as const) {
      L.polyline(tool === "area" ? [...at, at[0]] : at, { color, weight, interactive: false }).addTo(group);
      at.forEach((corner) => L.circleMarker(corner, { radius: weight - 1, color, fillColor: color, weight: 2, fillOpacity: 1, interactive: false }).addTo(group));
    }
    if (tool === "line") lineEnds(at, group);
    group.addTo(map);
    return () => { group.remove(); };
  }, [map, points, tool]);

  useEffect(() => {
    if (!map || !mark) return;
    const dot = L.circleMarker(latLng(mark), { radius: 6, weight: 2, color: "#0b0d10", fillColor: "#ffffff", fillOpacity: 1, interactive: false }).addTo(map);
    return () => { dot.remove(); };
  }, [map, mark]);

  useEffect(() => { box.current?.classList.toggle("drawing", Boolean(tool)); }, [map, tool]);

  const drawings = layers.drawings ? items : items.filter((item) => item === open);
  useEffect(() => {
    if (!map) return;
    const group = L.layerGroup();
    for (const { id, type, name, points } of drawings) {
      const at = points.map(latLng), color = id === open?.id ? "#f56a1d" : "#d62fa0";
      const on = { interactive: !tool, bubblingMouseEvents: false };
      // Only an area's outline can be clicked: the places inside it stay selectable.
      const path = type === "area" ? [...at, at[0]] : at;
      if (type === "area") L.polygon(at, { stroke: false, fillColor: color, fillOpacity: 0.2, interactive: false }).addTo(group);
      const shape = type === "note" ? L.circleMarker(at[0], { radius: 7, weight: 3, color: "#ffffff", fillColor: color, fillOpacity: 1, ...on }) : L.polyline(path, { color: "#ffffff", weight: 7, ...on });
      const label = document.createElement("span"); // as text: a name is never read as HTML
      label.textContent = name;
      shape.on("click", () => onOpen(id)).bindTooltip(label, { permanent: true, interactive: !tool, direction: type === "note" ? "right" : "center", offset: [type === "note" ? 8 : 0, 0], className: "drawing-name" }).addTo(group);
      if (type !== "note") L.polyline(path, { color, weight: 3, interactive: false }).addTo(group);
      if (type === "line" && id === open?.id) lineEnds(at, group);
    }
    group.addTo(map);
    return () => { group.remove(); };
  }, [map, layers.drawings, items, open, tool, onOpen]);

  useEffect(() => {
    if (map && open && !map.getBounds().intersects(L.latLngBounds(open.points.map(latLng)))) map.panTo(L.latLngBounds(open.points.map(latLng)).getCenter());
  }, [map, open?.id]);

  useEffect(() => {
    if (!map || !layers.track) return;
    const lines = data.track.map((line) => line.map(latLng));
    // A dark edge keeps the line readable on bright ground.
    const group = L.layerGroup([
      L.polyline(lines, { color: "#0b0d10", weight: 8, opacity: 0.7, interactive: false }),
      L.polyline(lines, { color: "#7fd4ff", weight: 5, interactive: false }),
    ]).addTo(map);
    return () => { group.remove(); };
  }, [map, data, layers.track]);

  useEffect(() => {
    if (!map) return;
    const group = L.layerGroup();
    const name = selected && "frame" in selected ? selected.frame : null;
    const connect = (f: MapData["frames"][number], color: string) =>
      f.gps && f.solved && L.polyline([latLng(f.gps), latLng(f.solved)], { color, weight: 2, interactive: false }).addTo(group);
    if (layers.offsets) for (const f of data.frames) connect(f, "#ffd84d");
    const dot = (f: MapData["frames"][number]) => {
      const at = framePosition(f);
      if (!at) return;
      const active = f.name === name;
      L.circleMarker(latLng(at), {
        radius: active ? 8 : far ? 2 : 5, weight: active ? 2 : far ? 1 : 2, color: active ? "#ffffff" : "#0b0d10",
        fillColor: active ? "#f56a1d" : "#ffffff", fillOpacity: f.solved || active ? 1 : 0.15, dashArray: f.solved ? undefined : "3 3", bubblingMouseEvents: false,
      }).on("click", (e: L.LeafletMouseEvent) => click.current({ frame: f.name }, e)).addTo(group);
    };
    const chosen = data.frames.find((f) => f.name === name);
    if (layers.frames) data.frames.filter((f) => f !== chosen).forEach(dot);
    if (chosen) { connect(chosen, "#f56a1d"); dot(chosen); }
    if (selected && "at" in selected) {
      L.circleMarker(latLng(selected.at), { radius: 11, weight: 6, color: "#ffffff", fill: false, interactive: false }).addTo(group);
      L.circleMarker(latLng(selected.at), { radius: 11, weight: 3, color: "#f56a1d", fillColor: "#f56a1d", fillOpacity: 0.25, interactive: false }).addTo(group);
    }
    group.addTo(map);
    return () => { group.remove(); };
  }, [map, data, selected, layers.frames, layers.offsets, far]);

  useEffect(() => {
    const at = selected && viewTarget(data.frames, selected)?.at;
    if (map && at && !map.getBounds().contains(latLng(at))) map.panTo(latLng(at));
  }, [map, data, selected]);

  return (
    <>
      <div ref={box} className="map" role="application" aria-label={`Map. Arrow keys move it, plus and minus zoom.${tool ? " Space places a point in the middle, Enter finishes, Backspace removes the last point, Escape cancels." : ""}`}
        onKeyDown={(e) => {
          if (e.key !== " " || !tool || !map) return;
          e.preventDefault();
          const { lat, lng } = map.getCenter();
          onPoint([lng, lat]);
        }} />
      <div className="north" aria-hidden="true">
        <svg width="16" height="22" viewBox="0 0 16 22"><path d="M8 1l6 19-6-4-6 4z" fill="currentColor" /></svg>
        Grid N
      </div>
      {(layers.picture === "dsm" || layers.picture === "dtm") && data.heights[layers.picture] && <Legend heights={data.heights} layer={layers.picture} slope={layers.slope} />}
      {data.heightAgreement?.status === "warn" && data.heightAgreement.message && <div className="float" role="alert">{data.heightAgreement.message}</div>}
      {data.orthophotoProblem && layers.picture === "none" && <div className="float" role="status">{data.orthophotoProblem} The map shows positions only.</div>}
      {tool && points.length > 0 && outsideHeights(points, data.heights) && (
        <div className="float" role="status">Part of this outline is outside the height data, so a volume or height over it will not be known.</div>
      )}
      {(layers.picture !== "none" || layers.contours) && tileError && (
        <div className="float" role="alert">
          <p style={{ marginBottom: 8 }}>Part of the picture could not be read. {tileError}</p>
          <Button onClick={() => { setTileError(null); setAttempt(attempt + 1); }}>Try again</Button>
        </div>
      )}
    </>
  );
}
