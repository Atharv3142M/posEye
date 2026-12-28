import { useState } from "react";
import type { useEngine } from "../hooks/useEngine";
import { SETUP_STEPS } from "../utils/engine";
import Button from "./Button";

/** Shown until the reconstruction engine is ready: where setup is, what is wrong, and the one thing to do next. */
export default function EngineSetup({ engine }: { engine: ReturnType<typeof useEngine> }) {
  const [retrying, setRetrying] = useState(false);
  if (engine.state === "ready") return null;
  const failed = engine.state === "failed";
  const percent = engine.progress ?? null;

  async function retry() {
    setRetrying(true);
    await window.dt?.retryEngineSetup?.().catch(() => {});
    setRetrying(false);
  }

  async function cancel() {
    await window.dt?.cancelEngineSetup?.().catch(() => {});
  }

  return (
    <section className="setup" aria-label="Engine setup">
      {engine.step >= 0 && (
        <ol className="setup-steps">
          {SETUP_STEPS.map((label, i) => (
            <li key={label} className={i < engine.step ? "done" : undefined} aria-current={i === engine.step ? "step" : undefined}>
              <i className={`dot ${i < engine.step ? "ok" : i > engine.step ? "" : failed ? "danger" : "active"}`} aria-hidden="true" />
              {label}
              {i < engine.step && <span className="visually-hidden">done</span>}
            </li>
          ))}
        </ol>
      )}
      <div className="spread">
        <div role={failed ? "alert" : undefined}>
          <h2>{engine.title}</h2>
          <p className="muted path">{engine.message}</p>
        </div>
        {!failed && engine.state === "working" && engine.step >= 0 && (
          <div className="row" style={{ flexShrink: 0 }}>
            <Button onClick={() => void cancel()}>Cancel setup</Button>
          </div>
        )}
        {failed && (
          <div className="row" style={{ flexShrink: 0 }}>
            {engine.phase === "docker_missing" && (
              <Button variant="primary" onClick={() => void window.dt?.openExternal("https://www.docker.com/products/docker-desktop")}>
                Get Docker Desktop
              </Button>
            )}
            <Button disabled={retrying} onClick={() => void retry()}>{retrying ? "Retrying…" : "Retry setup"}</Button>
          </div>
        )}
      </div>
      {!failed && (
        <div className={`track${percent === null ? " unknown" : ""}`} role="progressbar" aria-label={engine.title} aria-valuenow={percent ?? undefined}>
          <i style={percent === null ? undefined : { width: `${percent}%` }} />
        </div>
      )}
    </section>
  );
}
