import { useEffect, useRef, useState } from "react";
import { errorText, fetchJson, type SystemStatus } from "../api";
import Button from "./Button";

type Diagnostics = {
  platform: { os: string; release: string; version: string; machine: string };
  systemStatus: SystemStatus;
  pinnedImages: { cpuImage: string; gpuImage: string };
};

export default function DiagnosticsModal({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [data, setData] = useState<Diagnostics | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    dialog.current?.showModal();
    fetchJson<Diagnostics>("/system/diagnostics").then(setData).catch((err) => setError(errorText(err)));
  }, []);

  function save() {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `posEye-diagnostics-${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
  }

  const sys = data?.systemStatus;
  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="diagnostics">
      <header><h2 id="diagnostics">Diagnostics</h2></header>
      <div>
        {error && <p role="alert" className="danger">Could not collect diagnostics. {error}</p>}
        {!data && !error && <p className="muted">Collecting details from Docker, the engine and Windows…</p>}
        {data && sys && (
          <>
            <dl className="facts">
              <dt>System</dt><dd>{data.platform.os} {data.platform.version}, {data.platform.machine}</dd>
              <dt>Docker</dt><dd>{sys.docker.message || sys.docker.status}{sys.docker.version && ` (${sys.docker.version})`}</dd>
              <dt>Engine</dt><dd>{sys.nodeodm.message || sys.nodeodm.status}{sys.nodeodm.version && ` (${sys.nodeodm.version})`}</dd>
              <dt>Engine image</dt><dd><code>{data.pinnedImages.cpuImage}</code></dd>
              <dt>GPU engine image</dt><dd><code>{data.pinnedImages.gpuImage}</code></dd>
              <dt>FFmpeg</dt><dd className="path">{sys.ffmpeg?.path || sys.ffmpeg?.message}</dd>
              <dt>Graphics card</dt><dd>{sys.gpuName || "None detected"}</dd>
              <dt>CUDA in Docker</dt><dd>{sys.cudaAvailable ? "Available" : "Not available"}</dd>
            </dl>
            <p className="muted small" style={{ marginTop: 14 }}>The saved report leaves out passwords, access tokens and your Windows user name. Read it before you share it.</p>
          </>
        )}
      </div>
      <footer>
        <Button disabled={!data} onClick={save}>Save report</Button>
        <Button variant="primary" onClick={() => dialog.current?.close()}>Close</Button>
      </footer>
    </dialog>
  );
}
