"use strict";

// Desktop/WSL may take minutes on the first run. A successful probe, not the
// Desktop process launch, is what allows image provisioning to proceed.
async function waitForDocker({ probe, sleep, now = Date.now, timeoutMs = 240000 }) {
  const deadline = now() + timeoutMs;
  while (now() < deadline) {
    if (await probe(Math.min(8000, deadline - now()))) return true;
    const remaining = deadline - now();
    if (remaining > 0) await sleep(Math.min(3000, remaining));
  }
  return false;
}

function createEngineSetup({ provision, updateStatus, onError = () => {} }) {
  let attempt = null;
  return () => {
    if (attempt) return attempt;
    attempt = Promise.resolve().then(async () => {
      updateStatus("setup_checking", "Checking the reconstruction engine…");
      try {
        await provision();
        updateStatus("ready", "Reconstruction engine ready");
        return { ok: true };
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        onError(message);
        updateStatus(error?.phase || "nodeodm_offline", message);
        return { ok: false, error: message };
      }
    }).finally(() => { attempt = null; });
    return attempt;
  };
}

module.exports = { waitForDocker, createEngineSetup };
