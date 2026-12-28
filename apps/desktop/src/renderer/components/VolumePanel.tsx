import { useState } from "react";
import { errorText, fetchJson } from "../api";
import { formatArea, formatVolume, type Drawing, type Volume } from "../utils/measure";
import { withheldReason, type Eligibility } from "../utils/eligibility";
import Button from "./Button";
import { toast } from "./Toast";

type Props = { jobId: string; item: Drawing; onChange: (item: Drawing) => void; eligibility: Eligibility | null | undefined };
type Layer = "dsm" | "dtm";

const NAME: Record<Layer, string> = { dsm: "surface (DSM)", dtm: "ground (DTM)" };
const JSON_HEADERS = { "Content-Type": "application/json" };
const LIMIT_NOTE = "A planning figure from the drone's heights. Not for invoices, payments or survey-grade work. The engine is not repeatable: on Path5, two identical runs gave 30 m outlines up to 2,200 m³ apart, far more than the uncertainty here, which covers a shared height error only.";

/** How a saved volume is described: what it is measured on, against what, and how much it may be off. */
function baseText(base: Volume["base"]) {
  return typeof base === "string" ? `the ${NAME[base as Layer]}` : `a level plane at ${base.heightM.toFixed(2)} m`;
}

function numbers(v: Volume): [string, string][] {
  const rows: [string, string][] = [["Surface", NAME[v.surface]], ["Base", baseText(v.base)]];
  if (v.fillM3 == null) return [...rows, ["Not known", `${Math.max(1, Math.round(v.missing * 100))}% of the area has no heights`]];
  rows.push(["Fill (above the base)", formatVolume(v.fillM3)], ["Cut (below the base)", formatVolume(v.cutM3!)], ["Net", formatVolume(v.netM3!)]);
  if (v.areaM2 != null) rows.push(["Area over the heights", formatArea(v.areaM2)]);
  if (v.uncertaintyM3 != null) rows.push(["Uncertainty (shared height error only)", `±${formatVolume(v.uncertaintyM3)}, assuming 14 cm per height (not measured)`]);
  return rows;
}

/** Volume of an area against a level plane or the other layer. Shown beside the area; kept only when the user asks. */
export default function VolumePanel({ jobId, item, onChange, eligibility }: Props) {
  const layers = (["dsm", "dtm"] as const).filter((layer) => item.measured[layer]);
  const [surface, setSurface] = useState<Layer>(layers[0] ?? "dsm");
  const other: Layer = surface === "dsm" ? "dtm" : "dsm";
  const canUseOther = layers.includes(other);
  const [mode, setMode] = useState<"plane" | "layer">("plane");
  const [height, setHeight] = useState("");
  const [result, setResult] = useState<Volume | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const useLayer = mode === "layer" && canUseOther;

  // Without its area's numbers there is no volume to show or work out, so no controls either.
  if (item.withheld?.some((kind) => kind === "volume" || kind === "area")) {
    return <p className="small" role="status" style={{ margin: 0 }}><strong>Withheld.</strong> {withheldReason(eligibility, "volume")}</p>;
  }
  if (!layers.length) return <p className="muted small">Volumes need heights on this area, which this project does not have.</p>;

  function base(): { type: "plane"; heightM: number } | { type: "layer"; layer: Layer } | null {
    if (useLayer) return { type: "layer", layer: other };
    const value = Number(height);
    if (height.trim() === "" || !Number.isFinite(value)) { setProblem("Enter the height of the plane in metres."); return null; }
    return { type: "plane", heightM: value };
  }

  async function work() {
    const choice = base();
    if (!choice) return;
    setBusy(true); setProblem(null);
    try {
      setResult(await fetchJson<Volume>(`/jobs/${jobId}/map/volume`, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ surface, base: choice, points: item.points }) }));
    } catch (err) {
      setResult(null); setProblem(errorText(err));
    } finally { setBusy(false); }
  }

  async function keep() {
    const choice = base();
    if (!choice) return;
    setBusy(true);
    try {
      const saved = await fetchJson<Volume>(`/jobs/${jobId}/map/annotations/${item.id}/volume`, { method: "POST", headers: JSON_HEADERS, body: JSON.stringify({ surface, base: choice }) });
      onChange({ ...item, volume: saved });
      setResult(null);
      toast("Volume kept with this area", "ok");
    } catch (err) {
      toast(`Could not keep the volume. ${errorText(err)}`, "err");
    } finally { setBusy(false); }
  }

  async function forget() {
    setBusy(true);
    try {
      await fetchJson(`/jobs/${jobId}/map/annotations/${item.id}/volume`, { method: "DELETE" });
      onChange({ ...item, volume: null });
    } catch (err) {
      toast(`Could not remove the volume. ${errorText(err)}`, "err");
    } finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 8 }}>
      <p className="small" style={{ margin: 0 }}><strong>Volume</strong></p>
      {item.volume && (
        <>
          <dl className="facts">{numbers(item.volume).map(([label, value]) => <div key={label} style={{ display: "contents" }}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
          <div><Button variant="danger" disabled={busy} onClick={() => void forget()}>Remove volume</Button></div>
        </>
      )}
      <label className="field">Measured on
        <select value={surface} onChange={(e) => { setSurface(e.target.value as Layer); setResult(null); }}>
          {layers.map((layer) => <option key={layer} value={layer}>{NAME[layer]}</option>)}
        </select>
      </label>
      <label className="field">Against
        <select value={useLayer ? "layer" : "plane"} onChange={(e) => { setMode(e.target.value as "plane" | "layer"); setResult(null); }}>
          <option value="plane">A level plane</option>
          {canUseOther && <option value="layer">The {NAME[other]}</option>}
        </select>
      </label>
      {!useLayer && (
        <label className="field">Plane height (m)
          <input type="number" step="0.01" value={height} onChange={(e) => setHeight(e.target.value)} />
        </label>
      )}
      <div className="row"><Button disabled={busy} onClick={() => void work()}>Work out volume</Button></div>
      {problem && <p className="muted small" role="alert">{problem}</p>}
      {result && (
        <>
          <dl className="facts">{numbers(result).map(([label, value]) => <div key={label} style={{ display: "contents" }}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
          <div className="row"><Button variant="primary" disabled={busy} onClick={() => void keep()}>Keep with area</Button></div>
        </>
      )}
      <p className="muted small">{LIMIT_NOTE}</p>
    </div>
  );
}
