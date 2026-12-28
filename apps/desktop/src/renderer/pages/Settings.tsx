import { useEffect, useState } from "react";
import { fetchJson, type SystemStatus } from "../api";
import Button from "../components/Button";
import DiagnosticsModal from "../components/DiagnosticsModal";
import { useEngine } from "../hooks/useEngine";
import { useTheme, type Theme } from "../hooks/useTheme";

const THEMES: Record<Theme, string> = { auto: "Match Windows", light: "Light", dark: "Dark" };

export default function Settings() {
  const { theme, setTheme } = useTheme();
  const engine = useEngine();
  const [preset, setPreset] = useState(localStorage.getItem("dt-preset") || "balanced");
  const [fps, setFps] = useState(localStorage.getItem("dt-fps") || "3");
  const [blur, setBlur] = useState(localStorage.getItem("dt-blur") || "40");
  const [sys, setSys] = useState<SystemStatus | null>(null);
  const [gpuOn, setGpuOn] = useState(true);
  const [showDiagnostics, setShowDiagnostics] = useState(false);

  useEffect(() => {
    localStorage.setItem("dt-preset", preset);
    localStorage.setItem("dt-fps", fps);
    localStorage.setItem("dt-blur", blur);
  }, [preset, fps, blur]);

  useEffect(() => {
    void fetchJson<SystemStatus>("/system/status").then(setSys).catch(() => {});
    void window.dt?.getPrefs?.().then((prefs) => setGpuOn(prefs.gpu));
  }, []);

  function setGpu(next: boolean) {
    setGpuOn(next);
    void window.dt?.setPrefs?.({ gpu: next });
  }

  return (
    <main className="page">
      <div className="container narrow">
        <header className="page-head"><h1>Settings</h1></header>

        <section className="section">
          <h2>Theme</h2>
          <div className="segmented" role="radiogroup" aria-label="Theme">
            {(Object.keys(THEMES) as Theme[]).map((t) => (
              <label key={t}><input type="radio" name="theme" checked={theme === t} onChange={() => setTheme(t)} />{THEMES[t]}</label>
            ))}
          </div>
        </section>

        <section className="section">
          <h2>Defaults for new projects</h2>
          <div className="stack" style={{ maxWidth: 420 }}>
            <label className="field">
              Quality
              <select value={preset} onChange={(e) => setPreset(e.target.value)}>
                <option value="fast">Fast</option>
                <option value="balanced">Balanced</option>
                <option value="high">High</option>
                <option value="ultra">Ultra</option>
              </select>
            </label>
            <label className="field">
              Frames per second to extract
              <input type="number" step="0.5" min="0.5" max="5" value={fps} onChange={(e) => setFps(e.target.value)} />
              <small>How many frames are taken from each second of video before the sharpness check.</small>
            </label>
            <label className="field">
              Sharpness threshold
              <input type="number" min="0" value={blur} onChange={(e) => setBlur(e.target.value)} />
              <small>Frames blurrier than this are dropped. Higher values drop more frames. A frame is scored by the variance of its Laplacian.</small>
            </label>
          </div>
        </section>

        <section className="section">
          <h2>Graphics card</h2>
          <label className="check">
            <input type="checkbox" checked={gpuOn} onChange={(e) => setGpu(e.target.checked)} />
            <span>
              Use an NVIDIA graphics card when one is available
              <small>posEye falls back to the processor if Docker cannot use the card. Takes effect the next time posEye starts.</small>
            </span>
          </label>
        </section>

        <section className="section">
          <h2>This computer</h2>
          <dl className="facts">
            <dt>Engine</dt><dd>{engine.title}{sys?.nodeodm?.ok && sys.nodeodm.version ? `, NodeODM ${sys.nodeodm.version}` : ""}</dd>
            <dt>Docker</dt><dd>{sys ? (sys.docker.ok ? `Running${sys.docker.version ? `, version ${sys.docker.version}` : ""}` : sys.docker.message) : "Checking…"}</dd>
            <dt>Video decoder</dt><dd>{sys ? (sys.ffmpeg?.detected ? sys.ffmpeg.version?.split(" Copyright")[0] ?? "Available" : sys.ffmpeg?.message) : "Checking…"}</dd>
            <dt>Graphics card</dt><dd>{sys ? (sys.gpuAvailable ? `${sys.gpuName ?? "Detected"}${sys.cudaAvailable ? "" : ", not used for reconstruction"}` : "None detected; the processor is used") : "Checking…"}</dd>
            <dt>Memory</dt><dd>{sys ? `${sys.ramTotalGb.toFixed(0)} GB` : "Checking…"}</dd>
            <dt>Free disk space</dt><dd>{sys?.diskFreeGb != null ? `${sys.diskFreeGb.toFixed(0)} GB on the projects drive` : "Checking…"}</dd>
          </dl>
          <Button style={{ marginTop: 14 }} onClick={() => setShowDiagnostics(true)}>Open diagnostics</Button>
        </section>

        <section className="section">
          <h2>About</h2>
          <p>posEye {window.dt?.envSync()?.version}</p>
          <p className="muted">Your video, frames and models stay on this computer. posEye goes online only to download the reconstruction engine.</p>
        </section>

        <Licences />

        {showDiagnostics && <DiagnosticsModal onClose={() => setShowDiagnostics(false)} />}
      </div>
    </main>
  );
}

const LICENCE_FILES: [name: string, label: string][] = [
  ["LICENSE.txt", "posEye licence (GPLv3)"],
  ["THIRD_PARTY_NOTICES.md", "Third-party notices"],
  ["ffmpeg-notices/README.txt", "FFmpeg build and source"],
];

// Read-only view of the licence files packaged with the app. Each file is loaded on first request.
function Licences() {
  const [open, setOpen] = useState<string | null>(null);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function toggle(name: string) {
    if (open === name) { setOpen(null); return; }
    setOpen(name);
    setError(null);
    if (texts[name] !== undefined) return;
    const res = await window.dt?.readLicence?.(name);
    if (!res) setError("The licence files are only available in the desktop app.");
    else if (res.ok) setTexts((t) => ({ ...t, [name]: res.text }));
    else setError(res.error);
  }

  return (
    <section className="section" aria-labelledby="licences-heading">
      <h2 id="licences-heading">Licences</h2>
      <p className="muted">posEye is free software under the GNU GPL version 3. These files are packaged with the app.</p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
        {LICENCE_FILES.map(([name, label]) => (
          <Button key={name} aria-expanded={open === name} onClick={() => toggle(name)}>{label}</Button>
        ))}
      </div>
      {error && <p className="muted">{error}</p>}
      {open && texts[open] !== undefined && (
        <pre style={{ maxHeight: 360, overflow: "auto", whiteSpace: "pre-wrap", marginTop: 14, fontSize: 12 }}>{texts[open]}</pre>
      )}
    </section>
  );
}
