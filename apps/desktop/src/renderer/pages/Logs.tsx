import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { errorText, fetchJson, formatLocalTime } from "../api";
import Button from "../components/Button";
import { toast } from "../components/Toast";

type Entry = { ts: string; level?: string; message: string };

const LOGS: Record<string, (id?: string) => Promise<Entry[]>> = {
  "This project": (id) => fetchJson<{ events: Entry[] }>(`/jobs/${id}/logs`).then((d) => d.events ?? []),
  "App and engine setup": async () => (await window.dt?.getLogs()) ?? [],
  "Processing service": () => fetchJson<Entry[]>("/logs/app"),
};

const tone = (level = "") => (/error|critical/i.test(level) ? "danger" : /warn/i.test(level) ? "warn" : undefined);

export default function Logs() {
  const { id } = useParams();
  const [tab, setTab] = useState(id ? "This project" : "App and engine setup");
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(() => {
    let current = true;
    LOGS[tab](id)
      .then((next) => { if (current) { setEntries(next); setError(null); } })
      .catch((err) => { if (current) setError(errorText(err)); });
    return () => { current = false; };
  }, [tab, id]);

  useEffect(() => { setEntries(null); return load(); }, [load]);
  useEffect(() => { box.current?.scrollTo(0, box.current.scrollHeight); }, [entries]);

  function copy() {
    const text = (entries ?? []).map((e) => `${e.ts} ${e.level ?? ""} ${e.message}`).join("\n");
    void navigator.clipboard.writeText(text).then(() => toast("Log copied"), () => toast("Could not copy the log", "err"));
  }

  return (
    <main className="page">
      <div className="container">
        <header className="page-head">
          <h1>Logs</h1>
          <div className="row">
            <Button onClick={load}>Refresh</Button>
            <Button disabled={!entries?.length} onClick={copy}>Copy all</Button>
          </div>
        </header>
        <div className="segmented" role="group" aria-label="Log source" style={{ marginBottom: 12 }}>
          {Object.keys(LOGS).filter((name) => id || name !== "This project").map((name) => (
            <button key={name} type="button" aria-pressed={tab === name} onClick={() => setTab(name)}>{name}</button>
          ))}
        </div>
        {error && <p role="alert" className="notice is-danger" style={{ marginBottom: 12 }}>Could not load this log. {error}</p>}
        <div className="log tall" ref={box} tabIndex={0} role="log" aria-label={tab} aria-live="off">
          {entries === null && !error && <span className="muted">Loading…</span>}
          {entries?.length === 0 && <span className="muted">Nothing has been logged yet.</span>}
          {entries?.map((e, i) => <div key={i} className={tone(e.level)}><time>{formatLocalTime(e.ts)}</time>{e.message}</div>)}
        </div>
      </div>
    </main>
  );
}
