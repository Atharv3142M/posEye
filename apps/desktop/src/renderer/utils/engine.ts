/** Engine setup is a real sequence: Docker, then the engine download, then the engine answering. */
export const SETUP_STEPS = ["Docker", "Engine download", "Engine start"];

type Phase = { step: number; title: string; failed?: boolean };

const PHASES: Record<string, Phase> = {
  docker_starting: { step: 0, title: "Starting Docker" },
  docker_missing: { step: 0, title: "Docker Desktop is not installed", failed: true },
  docker_stopped: { step: 0, title: "Docker did not start", failed: true },
  docker_windows_mode: { step: 0, title: "Docker is set to Windows containers", failed: true },
  virtualization_disabled: { step: 0, title: "Hardware virtualization is turned off", failed: true },
  nodeodm_starting: { step: 1, title: "Checking the reconstruction engine" },
  nodeodm_pulling: { step: 1, title: "Downloading the reconstruction engine" },
  nodeodm_loading: { step: 1, title: "Installing the bundled reconstruction engine" },
  nodeodm_offline: { step: 1, title: "The engine download did not finish", failed: true },
  disk_full: { step: 1, title: "Not enough disk space for the engine", failed: true },
  nodeodm_waiting: { step: 2, title: "Starting the reconstruction engine" },
  port_conflict: { step: 2, title: "Port 3000 is in use", failed: true },
  nodeodm_error: { step: 2, title: "The reconstruction engine did not start", failed: true },
  setup_cancelled: { step: 0, title: "Engine setup was cancelled", failed: true },
  api_error: { step: -1, title: "The processing service is not running", failed: true },
};

export type Engine = { state: "ready" | "working" | "failed"; title: string; step: number };

/** `answering` is the live health check: the engine can stop after setup reported it ready. */
export function describeEngine(phase: string | undefined, answering: boolean | null): Engine {
  if (phase === "ready" || phase === undefined) {
    if (answering === false) return { state: "failed", title: "The reconstruction engine is not answering", step: 2 };
    return answering ? { state: "ready", title: "Engine ready", step: 3 } : { state: "working", title: "Checking the engine", step: phase ? 2 : 0 };
  }
  const known = PHASES[phase];
  if (!known) return { state: "working", title: "Starting posEye", step: 0 };
  return { state: known.failed ? "failed" : "working", title: known.title, step: known.step };
}
