"use strict";

const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

// Docker's documented per-machine and per-user install folders on Windows.
function dockerInstallDirs(env) {
  return [
    env.ProgramFiles && path.win32.join(env.ProgramFiles, "Docker", "Docker"),
    env.LOCALAPPDATA && path.win32.join(env.LOCALAPPDATA, "Programs", "DockerDesktop"),
  ].filter(Boolean);
}

/** Windows gives a running app no PATH updates, so Docker installed while posEye is open would stay invisible. */
function withDockerOnPath(pathVar, env) {
  const dirs = (pathVar || "").split(";").filter(Boolean);
  const known = new Set(dirs.map((d) => d.toLowerCase()));
  for (const root of dockerInstallDirs(env)) {
    const bin = path.win32.join(root, "resources", "bin");
    if (!known.has(bin.toLowerCase())) dirs.push(bin);
  }
  return dirs.join(";");
}

function findDockerDesktop(env, exists = fs.existsSync) {
  return dockerInstallDirs(env).map((root) => path.win32.join(root, "Docker Desktop.exe")).find((p) => exists(p)) || null;
}

/** The user cancelled setup. Retry is always offered afterwards, and finished parts are kept. */
function cancelledError() {
  return Object.assign(new Error("Engine setup was cancelled. Select Retry setup to continue; finished parts are kept."), { phase: "setup_cancelled" });
}

function throwIfCancelled(signal) {
  if (signal?.aborted) throw cancelledError();
}

/** Split "host:port/name:tag" at the last colon after the last slash, so a registry port is not read as a tag. */
function parseImageRef(image) {
  const slash = image.lastIndexOf("/");
  const colon = image.lastIndexOf(":");
  if (colon > slash) return { name: image.slice(0, colon), tag: image.slice(colon + 1) };
  return { name: image, tag: "latest" };
}

/** Fold one Docker pull event into `layers`. The percentage stays null until every layer has reported its size. */
function trackPull(layers, event) {
  const { id, status = "", progressDetail } = event;
  if (id && !/^Pulling from/i.test(status)) {
    const layer = layers.get(id) || { current: 0, total: null, done: false };
    if (/^Downloading/i.test(status) && progressDetail?.total) {
      layer.current = progressDetail.current || 0;
      layer.total = progressDetail.total;
    } else if (/^(Download complete|Verifying|Extracting|Pull complete|Already exists)/i.test(status)) {
      layer.done = true;
      layer.current = layer.total ?? 0;
    }
    layers.set(id, layer);
  }
  let downloaded = 0;
  let total = 0;
  let known = layers.size > 0;
  for (const layer of layers.values()) {
    downloaded += layer.current;
    total += layer.total ?? 0;
    if (layer.total === null && !layer.done) known = false;
  }
  return {
    downloaded,
    total: known && total ? total : null,
    percent: known && total ? Math.floor((downloaded / total) * 100) : null,
  };
}

/**
 * Pull through the Docker Engine API: `docker pull` prints no byte counts without a terminal, so a slow
 * download could not be told from a stalled one. Docker cancels the pull when this connection closes.
 */
function pullImage({ endpoint, image, digest, onProgress = () => {}, stallMs = 300000, signal }) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(cancelledError()); return; }
    const url = new URL(endpoint);
    const target = url.protocol === "npipe:" ? { socketPath: endpoint.replace(/^npipe:\/\//i, "") }
      : url.protocol === "tcp:" ? { host: url.hostname, port: url.port }
      : null;
    if (!target) {
      reject(new Error(`Docker endpoint ${url.protocol} is not supported; use Docker Desktop's local engine`));
      return;
    }
    const { name, tag } = parseImageRef(image);
    const layers = new Map();
    let failure = null;
    let stall;
    const req = http.request({ ...target, method: "POST", path: `/images/create?fromImage=${encodeURIComponent(name)}&tag=${encodeURIComponent(digest || tag)}` });
    let finished = false;
    const settle = (err) => {
      if (finished) return;
      finished = true;
      clearTimeout(stall);
      signal?.removeEventListener("abort", onAbort);
      if (err) { req.destroy(); reject(err); } else resolve();
    };
    const onAbort = () => settle(cancelledError());
    signal?.addEventListener("abort", onAbort, { once: true });
    const alive = () => {
      // Data can still arrive after a failure; re-arming the stall timer then would keep the process alive.
      if (finished) return;
      clearTimeout(stall);
      stall = setTimeout(() => settle(new Error(`The engine download received no data for ${Math.round(stallMs / 1000)} seconds (timeout)`)), stallMs);
    };
    const readLine = (line) => {
      if (!line.trim()) return;
      const event = JSON.parse(line);
      const message = event.errorDetail?.message || event.error || (!event.status && event.message);
      if (message) failure = new Error(message);
      else if (event.id && !/^Pulling from/i.test(event.status || "")) onProgress(trackPull(layers, event));
    };
    alive();
    req.on("error", settle);
    req.on("response", (res) => {
      let buffered = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => {
        alive();
        const lines = (buffered + chunk).split("\n");
        buffered = lines.pop();
        try { lines.forEach(readLine); } catch (err) { settle(err); }
      });
      res.on("error", settle);
      res.on("end", () => {
        try { readLine(buffered); } catch (err) { failure ||= err; }
        if (!failure && res.statusCode !== 200) failure = new Error(`Docker returned HTTP ${res.statusCode} for the engine download`);
        settle(failure);
      });
    });
    req.end();
  });
}

/** Turn a raw Docker failure into a phase and an instruction; errors that already carry a phase pass through. */
function explainEngineError(err) {
  if (err.phase) return err;
  const raw = String(err.message || err);
  const [phase, advice] =
    /no space left|not enough space|disk full/i.test(raw)
      ? ["disk_full", "The disk that holds Docker's data is full. Free some space, then select Retry setup."]
    : /port is already allocated|ports are not available|address already in use/i.test(raw)
      ? ["port_conflict", "Port 3000 is used by another program. Close it, then select Retry setup."]
    : /no such host|lookup |dial tcp|failed to do request|timeout|timed out|EOF|connection (reset|refused)|network is unreachable|TLS|received no data/i.test(raw)
      ? ["nodeodm_offline", "The reconstruction engine could not be downloaded. Check the internet connection, then select Retry setup; finished parts are kept."]
      : ["nodeodm_error", "The reconstruction engine could not start. Select Retry setup; if it fails again, export diagnostics."];
  return Object.assign(new Error(`${advice} (${raw.slice(0, 300)})`), { phase });
}


// Desktop/WSL may take minutes on the first run. A successful probe, not the
// Desktop process launch, is what allows image provisioning to proceed.
async function waitForDocker({ probe, sleep, now = Date.now, timeoutMs = 240000, signal }) {
  const deadline = now() + timeoutMs;
  while (now() < deadline) {
    throwIfCancelled(signal);
    if (await probe(Math.min(8000, deadline - now()))) return true;
    const remaining = deadline - now();
    if (remaining > 0) await sleep(Math.min(3000, remaining));
  }
  return false;
}

/**
 * Returns the start function, with `start.cancel()` attached. Cancelling aborts the running attempt at its
 * next checkpoint: a Docker pull is stopped by closing its connection, so Docker drops the partial download.
 */
function createEngineSetup({ provision, updateStatus, onError = () => {} }) {
  let attempt = null;
  let controller = null;
  const start = () => {
    if (attempt) return attempt;
    controller = new AbortController();
    const { signal } = controller;
    attempt = Promise.resolve().then(async () => {
      updateStatus("setup_checking", "Checking the reconstruction engine…");
      try {
        throwIfCancelled(signal); // cancel() may run before this deferred attempt starts
        await provision({ signal });
        updateStatus("ready", "Reconstruction engine ready");
        return { ok: true };
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        if (error?.phase === "setup_cancelled") {
          updateStatus("setup_cancelled", message);
          return { ok: false, error: message, cancelled: true };
        }
        onError(message);
        updateStatus(error?.phase || "nodeodm_offline", message);
        return { ok: false, error: message };
      }
    }).finally(() => { attempt = null; controller = null; });
    return attempt;
  };
  start.cancel = () => { controller?.abort(); };
  return start;
}

module.exports = { waitForDocker, createEngineSetup, withDockerOnPath, findDockerDesktop, trackPull, pullImage, explainEngineError, cancelledError, throwIfCancelled, parseImageRef };
