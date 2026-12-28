import { useEffect, useRef, useState } from "react";
import { ApiError, errorText, fetchJson } from "../api";
import { EXPORTS, headline, isWithheld, measuredRows, type Drawing } from "../utils/measure";
import { withheldReason, type Eligibility } from "../utils/eligibility";
import Button from "./Button";
import VolumePanel from "./VolumePanel";
import { toast } from "./Toast";

type Props = {
  jobId: string;
  items: Drawing[] | null;
  error: string | null;
  openId: string | null;
  basis?: string; // what the sizes rest on
  onRetry: () => void;
  onOpen: (id: string | null) => void;
  onChange: (item: Drawing) => void;
  onDelete: (item: Drawing) => void;
  onExport: (ext: string) => void;
  eligibility: Eligibility | null | undefined; // the quality report's statuses, for the reason a number is withheld
};

/** Name and note of one drawing. They are saved a moment after the last key, and when it is closed. */
function Description({ jobId, item, onChange }: { jobId: string; item: Drawing; onChange: (item: Drawing) => void }) {
  const [name, setName] = useState(item.name);
  const [note, setNote] = useState(item.note);
  const pending = useRef<(() => void) | null>(null);
  const saved = useRef({ name: item.name, note: item.note });

  useEffect(() => {
    if (!name.trim() || (name === saved.current.name && note === saved.current.note)) { pending.current = null; return; }
    const save = () => {
      pending.current = null;
      const before = saved.current;
      saved.current = { name, note };
      fetchJson<Drawing>(`/jobs/${jobId}/map/annotations/${item.id}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, note }) })
        .then(onChange).catch((err) => {
          saved.current = before;
          if (!(err instanceof ApiError && err.status === 404)) toast(`Could not save “${name}”. ${errorText(err)}`, "err"); // 404: deleted in the meantime
        });
    };
    pending.current = save;
    const timer = setTimeout(save, 600);
    return () => clearTimeout(timer);
  }, [jobId, item.id, name, note, onChange]);
  useEffect(() => () => pending.current?.(), []);

  return (
    <>
      <label className="field">Name<input type="text" maxLength={200} value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="field">Note<textarea rows={3} maxLength={10000} value={note} onChange={(e) => setNote(e.target.value)} /></label>
    </>
  );
}

/** Everything drawn on this project's map, with the open one's numbers. */
export default function Measurements({ jobId, items, error, openId, basis, onRetry, onOpen, onChange, onDelete, onExport, eligibility }: Props) {
  return (
    <section className="section">
      <h2>Notes and measurements</h2>
      {error && <><p className="muted" role="alert" style={{ marginBottom: 8 }}>{error}</p><Button onClick={onRetry}>Try again</Button></>}
      {items && !items.length && <p className="muted">Choose Note, Line or Area above the map and click where it goes. posEye keeps them with this project.</p>}
      {items && items.length > 0 && (
        <>
          <ul className="drawings">
            {items.map((item) => {
              const open = item.id === openId;
              return (
                <li key={item.id}>
                  <button type="button" aria-expanded={open} onClick={() => onOpen(open ? null : item.id)}><span>{item.name}</span><span className="muted">{headline(item)}</span></button>
                  {open && (
                    <div className="stack" style={{ gap: 8 }}>
                      {isWithheld(item.type, item.withheld) && (
                        <p className="small" role="status" style={{ margin: 0 }}><strong>Withheld.</strong> {withheldReason(eligibility, item.type === "line" ? "distance" : "area")}</p>
                      )}
                      {item.type !== "note" || item.measured.dsm || item.measured.dtm ? (
                        <dl className="facts">
                          {measuredRows(item.type, item.measured, item.withheld).map(([label, value]) => <div key={label} style={{ display: "contents" }}><dt>{label}</dt><dd>{value}</dd></div>)}
                        </dl>
                      ) : null}
                      {item.type !== "note" && basis && <p className="muted small">{basis}.</p>}
                      {item.type === "area" && <VolumePanel key={`volume-${item.id}`} jobId={jobId} item={item} onChange={onChange} eligibility={eligibility} />}
                      <Description key={item.id} jobId={jobId} item={item} onChange={onChange} />
                      <div><Button variant="danger" onClick={() => onDelete(item)}>Delete</Button></div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <p className="muted small" style={{ margin: "10px 0 4px" }}>Save all as</p>
          {items.some((item) => item.withheld?.length) && <p className="muted small" style={{ margin: "0 0 6px" }}>Withheld numbers are left out of these files.</p>}
          <div className="row">{EXPORTS.map((e) => <Button key={e.ext} title={e.hint} onClick={() => onExport(e.ext)}>{e.label}</Button>)}</div>
        </>
      )}
    </section>
  );
}
