import { useEffect, useState } from "react";
import { useHealth, type EngineStatus } from "../api";
import { describeEngine, type Engine } from "../utils/engine";

/** One view of the engine for every screen: setup state from Electron plus the live health check. */
export function useEngine(): Engine & Omit<EngineStatus, "phase"> & { phase?: string } {
  const health = useHealth(5_000);
  const [status, setStatus] = useState<EngineStatus | null>(null);

  useEffect(() => {
    let updated = false;
    const unsubscribe = window.dt?.onAppStatus?.((next) => {
      updated = true;
      setStatus(next);
    });
    void window.dt?.getStatus?.().then((first) => {
      if (!updated && first) setStatus(first);
    }).catch(() => {});
    return () => {
      updated = true;
      unsubscribe?.();
    };
  }, []);

  const nodeodm = health.nodeodm;
  const answering = !nodeodm || nodeodm.status === "checking" ? null : nodeodm.ok;
  const engine = describeEngine(status?.phase, answering);
  const stale = status?.phase === "ready" || !status; // "NodeODM ready" would contradict a failed health check
  return {
    ...engine,
    phase: status?.phase,
    message: stale ? "Select Retry setup to start it again. Finished projects still open." : status.message,
    progress: status?.progress,
  };
}
