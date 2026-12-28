import { useEffect, useState } from "react";
import { downloadAsset, errorText, fetchJson } from "../api";
import Button from "./Button";
import { toast } from "./Toast";

/** The details a shared record can keep. Each starts removed; the person keeps what they choose to share. */
export const RECORD_DETAILS: { id: string; label: string; detail: string }[] = [
  { id: "names", label: "Names", detail: "Project name, file names, and the notes and reasons you wrote" },
  { id: "times", label: "Times", detail: "When the project was made, processed and resumed, and frame times" },
  { id: "place", label: "Place", detail: "Coordinate system, which shows the region" },
  { id: "sensors", label: "Drone, camera and computer", detail: "Altitude labels, camera models and the operating system" },
];

type Preview = { removedPaths: string[]; kept: string[] };

/** Shows what a shared record would keep before anything is saved. Hashes always stay. */
export default function ShareRecord({ jobId, name }: { jobId: string; name: string }) {
  const [keep, setKeep] = useState<string[]>([]);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    const query = keep.length ? `?keep=${encodeURIComponent(keep.join(","))}` : "";
    fetchJson<Preview>(`/jobs/${encodeURIComponent(jobId)}/record/preview${query}`)
      .then((p) => current && (setPreview(p), setProblem(null)))
      .catch((err) => current && (setPreview(null), setProblem(errorText(err))));
    return () => { current = false; };
  }, [jobId, keep]);

  function toggle(id: string, on: boolean) {
    setKeep((k) => (on ? [...k.filter((x) => x !== id), id] : k.filter((x) => x !== id)));
  }

  function save() {
    const asset = keep.length ? `record-keep-${[...keep].sort().join("-")}.zip` : "record.zip";
    downloadAsset(jobId, asset, `${name}_shared-record.zip`)
      .then((saved) => saved && toast("Saved the shared record"))
      .catch((err) => toast(`Could not save the record. ${errorText(err)}`, "err"));
  }

  return (
    <div className="stack" style={{ padding: "8px 12px", maxWidth: 320 }} aria-labelledby="share-record-head">
      <strong id="share-record-head">Shared record</strong>
      <p className="muted small">Choose what to keep. Everything else is removed. Hashes stay, so the receiver can check their own copies of the files.</p>
      {RECORD_DETAILS.map((d) => (
        <label className="check" key={d.id}>
          <input type="checkbox" checked={keep.includes(d.id)} onChange={(e) => toggle(d.id, e.target.checked)} />
          <span>{d.label}<small>{d.detail}</small></span>
        </label>
      ))}
      {problem && <p role="alert" className="danger small">{problem}</p>}
      {preview && (
        <p className="muted small" aria-live="polite">
          {preview.removedPaths.length} details will be removed. Kept: {preview.kept.length ? preview.kept.join(", ") : "none"}.
        </p>
      )}
      <Button variant="ghost" disabled={!preview} onClick={save}>Save shared record<span className="muted small">ZIP</span></Button>
    </div>
  );
}
