/**
 * posEye Electron Main Process
 * Handles: window creation, Python API spawning, Docker/NodeODM lifecycle, IPC
 */
"use strict";

const electron = require("electron");
const { app, BrowserWindow, dialog, ipcMain, shell, protocol, net: electronNet } =
  typeof electron === "object" && electron !== null ? electron : {};
const { pathToFileURL } = require("node:url");

// Register custom secure application scheme BEFORE app.whenReady()
if (protocol?.registerSchemesAsPrivileged) {
  protocol.registerSchemesAsPrivileged([
    {
      scheme: "poseye",
      privileges: {
        standard: true,
        secure: true,
        allowServiceWorkers: true,
        supportFetchAPI: true,
        corsEnabled: true,
      },
    },
  ]);
}
const path = require("node:path");
const { spawn, execFile, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const os = require("node:os");
const crypto = require("node:crypto");
const { Readable } = require("node:stream");
const { pipeline } = require("node:stream/promises");
const { waitForDocker, createEngineSetup, withDockerOnPath, findDockerDesktop, pullImage, explainEngineError, throwIfCancelled, parseImageRef } = require("./docker_startup.cjs");
const { planNodeOdm, provisionNodeOdm, isPosEyeManaged, buildDockerRunArgs, IMAGE_DIGESTS, repoDigestsMatch } = require("./nodeodm_plan.cjs");
const { readLicenceFile } = require("./licences.cjs");
const { VIDEO_EXTENSIONS, SRT_EXTENSIONS, GCP_EXTENSIONS, isGrantablePath } = require("./import_grants.cjs");

// Also inherited by the orchestrator, which looks for docker on PATH too.
if (process.platform === "win32") process.env.PATH = withDockerOnPath(process.env.PATH, process.env);

// ─── Configuration ────────────────────────────────────────────────────────────
const API_PORT = parseInt(process.env.DT_PORT || "8765", 10);
const API_BASE = process.env.DT_API || `http://127.0.0.1:${API_PORT}`;
const API_TOKEN = process.env.DT_API_TOKEN || crypto.randomBytes(16).toString("hex");
// Only the main process and the engine hold this. It is never sent to the renderer.
const GRANT_TOKEN = crypto.randomBytes(16).toString("hex");
const APP_VERSION = (() => {
  try {
    return require("../package.json").version || "unknown";
  } catch {
    return "unknown";
  }
})();
const NODEODM_URL = process.env.NODEODM_URL || "http://127.0.0.1:3000";
const STARTUP_TIMEOUT_MS = 120000;     // orchestrator: the first unpacked launch can sit in an antivirus scan
const NODEODM_TIMEOUT_MS = 120000;     // NodeODM container start
const NODEODM_REUSE_TIMEOUT_MS = 45000; // a container that is already running
const LOW_DISK_GB = 20;

// ─── State ────────────────────────────────────────────────────────────────────
let mainWindow = null;
let apiProc = null;
let apiExited = false;
let apiStartupProblem = ""; // the backend's own one-line reason for refusing to start, shown to the person
let apiReadyForSetup = false;
let servicesPromise = null;
let quitConfirmed = false;
let startupStatus = { phase: "starting", message: "Initializing…" };
const appLog = [];   // circular log for IPC exposure
let nodeOdmProvisionPromise = null;

// shell.openExternal returns a promise that rejects when no handler exists; log it instead of leaving it unhandled.
function openExternalSafely(url) {
  shell.openExternal(url).catch((err) => log("warn", `Could not open an external link: ${err?.message || err}`));
}

// ─── Logging ──────────────────────────────────────────────────────────────────
function log(level, message) {
  const entry = { ts: new Date().toISOString(), level, message };
  appLog.push(entry);
  if (appLog.length > 500) appLog.shift();
  const prefix = `[posEye:${level.toUpperCase()}]`;
  if (level === "error") console.error(prefix, message);
  else console.log(prefix, message);
  // Forward to renderer if window exists
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("app-log", entry);
  }
}

// ─── Path helpers ─────────────────────────────────────────────────────────────
function repoRoot() {
  if (app.isPackaged) return path.dirname(app.getPath("exe"));
  // In dev: electron/main.cjs → desktop/ → apps/ → repo/
  return path.resolve(__dirname, "..", "..", "..");
}

function ffmpegPath() {
  if (process.env.FFMPEG_PATH && fs.existsSync(process.env.FFMPEG_PATH)) {
    return process.env.FFMPEG_PATH;
  }
  // Packaged: bundled in resources
  if (app.isPackaged) {
    const bundled = path.join(process.resourcesPath, "ffmpeg.exe");
    if (fs.existsSync(bundled)) return bundled;
  }
  // Dev: third_party/ffmpeg.exe
  const candidates = [
    path.join(repoRoot(), "third_party", "ffmpeg.exe"),
    path.join(repoRoot(), "third_party", "ffmpeg", "bin", "ffmpeg.exe"),
  ];
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return findOnPath("ffmpeg") || "";
}

function readPrefs() {
  const defaults = { gpu: true };
  try {
    if (!app?.getPath) return defaults;
    const file = path.join(app.getPath("userData"), "preferences.json");
    if (!fs.existsSync(file)) return defaults;
    return { ...defaults, ...JSON.parse(fs.readFileSync(file, "utf8")) };
  } catch {
    return defaults;
  }
}

function writePrefs(partial) {
  const next = { ...readPrefs(), ...partial };
  const file = path.join(app.getPath("userData"), "preferences.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(next));
  return next;
}

function resolveAppIcon() {
  const candidates = [
    app?.isPackaged && process.resourcesPath ? path.join(process.resourcesPath, "posEye.ico") : null,
    path.join(__dirname, "posEye.ico"),
    path.join(__dirname, "posEye.png"),
  ].filter(Boolean);
  return candidates.find((candidate) => fs.existsSync(candidate));
}

function orchestratorExe() {
  // Packaged: check bundled branded executable ONLY
  if (app.isPackaged) {
    const exe = path.join(process.resourcesPath, "posEye.Orchestrator.exe");
    if (fs.existsSync(exe)) return { cmd: exe, args: [], useExe: true };
  }
  // Dev mode: check third_party
  const devExe = path.join(repoRoot(), "third_party", "posEye.Orchestrator.exe");
  if (fs.existsSync(devExe)) return { cmd: devExe, args: [], useExe: true };
  const legacyExe = path.join(repoRoot(), "third_party", "orchestrator.exe");
  if (fs.existsSync(legacyExe)) return { cmd: legacyExe, args: [], useExe: true };
  return null;
}

function pythonCmd() {
  if (process.env.DT_PYTHON && fs.existsSync(process.env.DT_PYTHON)) {
    return process.env.DT_PYTHON;
  }
  // Dev venv
  const venv = path.join(repoRoot(), ".venv", "Scripts", "python.exe");
  if (fs.existsSync(venv)) return venv;
  // Python launcher versions
  const launchers = ["py", "python3", "python"];
  for (const l of launchers) {
    try {
      // Try to find it on PATH (synchronous existence check via which-like)
      const found = findOnPath(l);
      if (found) return found;
    } catch { /* skip */ }
  }
  return "python";
}

function findOnPath(bin) {
  const ext = process.platform === "win32" ? ".exe" : "";
  const fullBin = bin.endsWith(".exe") ? bin : bin + ext;
  const pathDirs = (process.env.PATH || "").split(path.delimiter);
  for (const dir of pathDirs) {
    const full = path.join(dir, fullBin);
    if (fs.existsSync(full)) return full;
    // Also try without extension (bat/cmd on Windows)
    if (process.platform === "win32") {
      for (const ext2 of [".cmd", ".bat"]) {
        const f2 = path.join(dir, bin + ext2);
        if (fs.existsSync(f2)) return f2;
      }
    }
  }
  return null;
}

// ─── Process utilities ────────────────────────────────────────────────────────
function run(cmd, args, opts = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { windowsHide: true, ...opts });
    let out = "";
    let err = "";
    child.stdout?.on("data", (d) => { out += d.toString(); });
    child.stderr?.on("data", (d) => { err += d.toString(); });
    child.on("error", (e) => reject(new Error(`${cmd}: ${e.message}`)));
    child.on("close", (code) => {
      if (code === 0) resolve(out.trim());
      else reject(new Error(err.trim() || out.trim() || `${cmd} exited with code ${code}`));
    });
  });
}

function runWithTimeout(cmd, args, timeoutMs, opts = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, { windowsHide: true, ...opts });
    let out = "";
    let err = "";
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      try {
        child.kill();
      } catch {}
      reject(new Error(`${cmd} timed out after ${timeoutMs}ms`));
    }, timeoutMs);

    child.stdout?.on("data", (d) => { out += d.toString(); });
    child.stderr?.on("data", (d) => { err += d.toString(); });
    child.on("error", (e) => {
      clearTimeout(timer);
      reject(new Error(`${cmd}: ${e.message}`));
    });
    child.on("close", (code) => {
      clearTimeout(timer);
      if (timedOut) return;
      if (code === 0) resolve(out.trim());
      else reject(Object.assign(new Error(err.trim() || out.trim() || `${cmd} exited with code ${code}`), { code }));
    });
  });
}

async function isPortInUse(port) {
  // Windows lets us bind 127.0.0.1 while another program holds the same port on 0.0.0.0, so try connecting first.
  const answers = await new Promise((resolve) => {
    const socket = net.connect({ port, host: "127.0.0.1", timeout: 1000 });
    const done = (value) => { socket.destroy(); resolve(value); };
    socket.once("connect", () => done(true));
    socket.once("error", () => done(false));
    socket.once("timeout", () => done(false));
  });
  if (answers) return true;
  return new Promise((resolve) => {
    const server = net.createServer();
    server.once("error", () => resolve(true));
    server.once("listening", () => { server.close(() => resolve(false)); });
    server.listen(port, "127.0.0.1");
  });
}

// ─── System checks ────────────────────────────────────────────────────────────
async function checkVirtualization() {
  try {
    await runWithTimeout("powershell.exe", [
      "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
      "if ((Get-CimInstance Win32_ComputerSystem).HypervisorPresent -or (Get-CimInstance Win32_Processor | Select-Object -First 1).VirtualizationFirmwareEnabled) { exit 0 }; exit 2",
    ], 8000);
    return true;
  } catch (err) {
    return err.code !== 2; // only an explicit "disabled" counts; a failed query proves nothing
  }
}

/** Probe for waitForDocker. Windows-container mode never becomes ready by waiting, so it fails at once. */
async function isDockerLinuxEngineReady(timeoutMs = 8000) {
  const osType = await runWithTimeout("docker", ["info", "--format", "{{.OSType}}"], timeoutMs).catch(() => "");
  if (osType === "windows") {
    throw Object.assign(new Error(
      "Docker is set to Windows containers. Right-click the Docker icon in the taskbar, choose “Switch to Linux containers”, then select Retry setup."
    ), { phase: "docker_windows_mode" });
  }
  return osType === "linux";
}

function tryStartDockerDesktop() {
  // A custom install folder is only visible through its CLI on PATH: <root>/resources/bin/docker.exe
  const nearCli = path.join(path.dirname(findOnPath("docker") || ""), "..", "..", "Docker Desktop.exe");
  const executable = findDockerDesktop(process.env) || (fs.existsSync(nearCli) ? nearCli : null);
  if (!executable) {
    log("warn", "Docker Desktop not found next to its command-line tool or in its standard folders");
    return;
  }
  log("info", "Launching Docker Desktop");
  const child = spawn(executable, [], { detached: true, stdio: "ignore" });
  child.once("error", (err) => log("warn", `Could not launch Docker Desktop: ${err.message}`));
  child.unref();
}

async function ensureDocker(signal) {
  throwIfCancelled(signal);
  if (!findOnPath("docker")) {
    throw Object.assign(new Error("Install Docker Desktop, then select Retry setup."), { phase: "docker_missing" });
  }
  if (!(await isDockerLinuxEngineReady())) {
    updateStatus("docker_starting", "Waiting for Docker’s Linux engine. Complete any Docker Desktop prompts.");
    tryStartDockerDesktop();
    const virtualization = await checkVirtualization();
    const ready = await waitForDocker({
      probe: isDockerLinuxEngineReady,
      sleep,
      signal,
      ...(virtualization ? {} : { timeoutMs: 45000 }),
    });
    if (!ready && !virtualization) {
      throw Object.assign(new Error(
        "Hardware virtualization is turned off, so Docker cannot start. Enable Intel VT-x or AMD-V (SVM) in the BIOS/UEFI settings, restart Windows, then open posEye again."
      ), { phase: "virtualization_disabled" });
    }
    if (!ready) {
      throw Object.assign(new Error(
        "Docker’s Linux engine did not become ready. Finish any Docker or WSL setup, then select Retry setup."
      ), { phase: "docker_stopped" });
    }
  }
  log("info", "Docker Linux engine is ready");
}

// ─── Path & IPC Security Helpers ──────────────────────────────────────────
/** Staged frames folder of a job, or null for anything that is not a plain orchestrator job id. */
function jobFramesDir(jobsDir, jobId) {
  if (typeof jobId !== "string" || !/^[a-f0-9]{12}$/.test(jobId)) return null;
  return path.join(jobsDir, jobId, "extract", "frames");
}

function resolveAppAssetPath(reqUrl, distDir) {
  if (!reqUrl || typeof reqUrl !== 'string') {
    return { error: 'Invalid URL', status: 400 };
  }

  // Reject path traversal, backslashes, or encoded dots in raw URL string
  // (WHATWG URL parsing collapses leading /../ to /, masking traversal)
  const lowerUrl = reqUrl.toLowerCase();
  if (
    lowerUrl.includes('/..') ||
    lowerUrl.includes('../') ||
    lowerUrl.includes('\\') ||
    lowerUrl.includes('%2e%2e') ||
    lowerUrl.includes('%252e')
  ) {
    return { error: 'Forbidden: path traversal detected', status: 403 };
  }

  let parsed;
  try {
    parsed = new URL(reqUrl);
  } catch {
    return { error: "Invalid URL", status: 400 };
  }

  // 1. Hostname must be exactly "app" and protocol "poseye:"
  if (parsed.protocol !== "poseye:" || parsed.hostname !== "app") {
    return { error: "Forbidden: invalid protocol or host", status: 403 };
  }

  const rawPathname = parsed.pathname || "";
  let decodedPath;
  try {
    decodedPath = decodeURIComponent(rawPathname);
  } catch {
    return { error: "Bad Request: invalid URL encoding", status: 400 };
  }

  // 2. Reject Windows backslash traversal in raw or decoded path
  if (rawPathname.includes("\\") || decodedPath.includes("\\")) {
    return { error: "Forbidden: backslash path separator", status: 403 };
  }

  // 3. Clean leading slashes
  let cleanPath = decodedPath.replace(/^\/+/, "");
  if (!cleanPath) cleanPath = "index.html";

  // 4. Reject traversal tokens, drive letters, colons
  const segments = cleanPath.split("/");
  for (const seg of segments) {
    if (seg === ".." || seg === "." || seg.includes(":") || seg.includes("\\")) {
      return { error: "Forbidden: path traversal segment", status: 403 };
    }
  }

  const resolvedDist = path.resolve(distDir);
  const targetFile = path.resolve(resolvedDist, cleanPath);

  // 5. Containment check via path.relative() to reject sibling prefixes (e.g. dist2, dist-other)
  const rel = path.relative(resolvedDist, targetFile);
  if (rel.startsWith("..") || path.isAbsolute(rel) || rel === "") {
    return { error: "Forbidden: outside asset root", status: 403 };
  }

  // 6. Realpath check if target exists to prevent symlink escapes
  if (fs.existsSync(targetFile)) {
    let realDist;
    let realTarget;
    try {
      realDist = fs.existsSync(resolvedDist) ? fs.realpathSync(resolvedDist) : resolvedDist;
      realTarget = fs.realpathSync(targetFile);
    } catch {
      return { error: "Forbidden: cannot resolve real path", status: 403 };
    }

    const realRel = path.relative(realDist, realTarget);
    if (realRel.startsWith("..") || path.isAbsolute(realRel) || realRel === "") {
      return { error: "Forbidden: symlink outside asset root", status: 403 };
    }

    const stat = fs.statSync(realTarget);
    if (stat.isFile()) {
      return { filePath: realTarget, isSpaFallback: false };
    }
  }

  // 6b. Draco nested-route remap: when any sub-path includes "/draco/", rewrite
  //     to the canonical top-level dist/draco/ location. Handles requests from
  //     nested routes like /viewer/job-123 where relative paths would point to
  //     viewer/job-123/draco/ instead of the bundled draco/ at the dist root.
  if (cleanPath.includes('draco/')) {
    const dracoIdx = cleanPath.indexOf('draco/');
    const dracoRelative = cleanPath.slice(dracoIdx);
    const remappedFile = path.resolve(resolvedDist, dracoRelative);
    const remappedRel = path.relative(resolvedDist, remappedFile);
    if (!remappedRel.startsWith('..') && !path.isAbsolute(remappedRel) && remappedRel !== '' && fs.existsSync(remappedFile)) {
      let realDist;
      let realRemapped;
      try {
        realDist = fs.existsSync(resolvedDist) ? fs.realpathSync(resolvedDist) : resolvedDist;
        realRemapped = fs.realpathSync(remappedFile);
      } catch {
        return { error: "Forbidden: cannot resolve real path", status: 403 };
      }
      const realRemappedRel = path.relative(realDist, realRemapped);
      if (!realRemappedRel.startsWith('..') && !path.isAbsolute(realRemappedRel) && realRemappedRel !== '') {
        return { filePath: realRemapped, isSpaFallback: false };
      }
    }
  }

  // 7. Static-asset guard: binary/static extensions MUST NOT fall back to index.html
  // If the file doesn't exist, return 404. Only extensionless or .html paths get SPA fallback.
  const STATIC_EXTENSIONS = /\.(wasm|js|mjs|cjs|css|map|png|jpg|jpeg|gif|svg|ico|webp|ttf|woff|woff2|otf|glb|gltf|json|txt|xml)$/i;
  const lastSeg = cleanPath.split("/").pop() || "";
  if (STATIC_EXTENSIONS.test(lastSeg)) {
    return { error: "Not Found", status: 404 };
  }

  // 8. Normal SPA fallback for client-side routing (e.g. /projects, /viewer/123)
  const indexPath = path.join(resolvedDist, "index.html");
  if (fs.existsSync(indexPath)) {
    return { filePath: indexPath, isSpaFallback: true };
  }

  return { error: "Not Found", status: 404 };
}

const PINNED_NODEODM_VERSION = "3.6.2";
const PINNED_CPU_IMAGE = `opendronemap/nodeodm:${PINNED_NODEODM_VERSION}`;
const PINNED_GPU_IMAGE = `opendronemap/nodeodm:${PINNED_NODEODM_VERSION}-gpu`;
const PINNED_IMAGE = PINNED_CPU_IMAGE;

function verifyNodeOdmInfo(info, expectedVersion = PINNED_NODEODM_VERSION) {
  if (!info || typeof info !== "object" || Array.isArray(info)) return false;
  if (typeof info.version !== "string") return false;
  const v = info.version.trim();
  return v === expectedVersion;
}

function evaluateContainerCompatibility(container, { pinnedImage = PINNED_IMAGE, pinnedImageId = null } = {}) {
  if (!container || typeof container !== "object") {
    return { canReuse: false, reason: "missing" };
  }
  // 1. Exact image tag match (either CPU or GPU pinned tag)
  if (
    container.configImage === pinnedImage ||
    container.configImage === PINNED_CPU_IMAGE ||
    container.configImage === PINNED_GPU_IMAGE
  ) {
    return { canReuse: true, reason: "pinned_image_match" };
  }
  // 2. Exact image ID match (alternative tag or digest pointing to same image)
  if (pinnedImageId && typeof pinnedImageId === "string" && pinnedImageId.trim()) {
    const cleanId = pinnedImageId.trim();
    if (container.imageId && typeof container.imageId === "string" && container.imageId.includes(cleanId)) {
      return { canReuse: true, reason: "pinned_id_match" };
    }
  }
  return {
    canReuse: false,
    reason: "incompatible_image",
    image: container.configImage || "unknown",
  };
}

function validateSender(e, { targetWebContentsId, targetMainFrame, isPackaged } = {}) {
  if (!e || !e.sender) return false;
  if (targetWebContentsId !== undefined && e.sender.id !== targetWebContentsId) return false;
  if (targetMainFrame && e.senderFrame && e.senderFrame !== targetMainFrame) return false;

  const frameUrl = e.senderFrame?.url || e.sender?.getURL?.() || "";
  if (!frameUrl) return false;

  try {
    const parsed = new URL(frameUrl);
    if (isPackaged) {
      return parsed.protocol === "poseye:" && parsed.hostname === "app";
    }
    const isDev = parsed.origin === "http://127.0.0.1:5173" || parsed.origin === "http://localhost:5173";
    const isApp = parsed.protocol === "poseye:" && parsed.hostname === "app";
    return isDev || isApp;
  } catch {
    return false;
  }
}

// ─── NodeODM management ───────────────────────────────────────────────────────
async function waitForUrl(url, ms = 60000, label = "service", signal) {
  const start = Date.now();
  let lastError = "";
  while (Date.now() - start < ms) {
    throwIfCancelled(signal);
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(4000) });
      if (res.ok) return;
    } catch (e) {
      lastError = e.message;
    }
    await sleep(500);
  }
  throw Object.assign(
    new Error(`${label} did not respond within ${Math.round(ms / 1000)} seconds. Select Retry setup; if it fails again, export diagnostics. (${lastError})`),
    { phase: "nodeodm_error" } // a silent container is not a download problem
  );
}

async function ensureNodeOdm(signal) {
  if (nodeOdmProvisionPromise) {
    return nodeOdmProvisionPromise;
  }
  nodeOdmProvisionPromise = (async () => {
    try {
      return await _ensureNodeOdmInternal(signal);
    } finally {
      nodeOdmProvisionPromise = null;
    }
  })();
  return nodeOdmProvisionPromise;
}

async function imageRepoDigests(ref) {
  const out = await run("docker", ["image", "inspect", "--format", "{{json .RepoDigests}}", ref]).catch(() => "");
  try {
    const list = JSON.parse((out || "").trim());
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

async function inspectDockerContainer(name) {
  const out = await run("docker", ["inspect", "--format", "{{json .}}", name]).catch(() => "");
  if (!out || !out.trim()) return null;
  try {
    const data = JSON.parse(out.trim());
    const deviceRequests = JSON.stringify(data?.HostConfig?.DeviceRequests || []);
    const runtime = data?.HostConfig?.Runtime || "";
    return {
      name: (data?.Name || name).replace(/^\/+/, ""),
      status: data?.State?.Status || "",
      image: data?.Config?.Image || "",
      configImage: data?.Config?.Image || "",
      imageId: data?.Image || "",
      repoDigests: data?.Image ? await imageRepoDigests(data.Image) : [],
      labels: data?.Config?.Labels || {},
      hasGpu: /gpu|nvidia/i.test(deviceRequests) || /nvidia/i.test(runtime),
      publicPort: Object.values(data?.HostConfig?.PortBindings || {}).flat().some((b) => b && b.HostIp !== "127.0.0.1"),
    };
  } catch {
    return null;
  }
}

async function _ensureNodeOdmInternal(signal) {
  log("info", `Checking NodeODM container (pinned CPU: ${PINNED_CPU_IMAGE}, GPU: ${PINNED_GPU_IMAGE})...`);

  // 1. If an external or non-poseye-nodeodm instance is already responding on NODEODM_URL, reuse it
  try {
    const res = await fetch(`${NODEODM_URL}/info`, { signal: AbortSignal.timeout(3000) });
    if (res.ok) {
      const info = await res.json().catch(() => null);
      if (verifyNodeOdmInfo(info)) {
        const parsed = new URL(NODEODM_URL);
        const isLoopback = parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost";
        if (!isLoopback) {
          log("info", `Remote NodeODM available and verified at ${NODEODM_URL} (version: ${info.version})`);
          return true;
        }
        const existingLocal = await inspectDockerContainer("poseye-nodeodm");
        if (!existingLocal) {
          log("info", `External NodeODM available and verified at ${NODEODM_URL} (version: ${info.version})`);
          return true;
        }
      } else {
        log("warn", `NodeODM responded on ${NODEODM_URL} but returned invalid info: ${JSON.stringify(info)}`);
      }
    }
  } catch { /* not running yet */ }

  await ensureDocker(signal);
  throwIfCancelled(signal);
  updateStatus("nodeodm_starting", "Checking the pinned NodeODM image…");

  // Find a port conflict before a multi-gigabyte download, not after it.
  if ((await inspectDockerContainer("poseye-nodeodm"))?.status !== "running" && (await isPortInUse(3000))) {
    throw Object.assign(new Error("Port 3000 is used by another program or reserved by Windows. Free it, then select Retry setup."), { phase: "port_conflict" });
  }

  let tarAttempted = false;
  const ops = {
    log,
    hostGpuUsable: async () => {
      try {
        await runWithTimeout("nvidia-smi", ["-L"], 4000);
        return true;
      } catch {
        return false;
      }
    },
    inspectContainer: inspectDockerContainer,
    imageLocal: async (image) => {
      try {
        const out = await run("docker", ["images", "-q", image]);
        return Boolean(out && out.trim());
      } catch {
        return false;
      }
    },
    imageVerified: async (image) => {
      // The image counts only when its registry digest is the pinned one, so a moved tag is not trusted.
      const repoDigests = await imageRepoDigests(image);
      return repoDigestsMatch(repoDigests, image);
    },
    loadOfflineTar: async (image) => {
      throwIfCancelled(signal);
      if (tarAttempted || image !== PINNED_CPU_IMAGE) return false;
      tarAttempted = true;
      const tarPaths = [
        path.join(repoRoot(), "third_party", "nodeodm.tar"),
        app?.isPackaged ? path.join(process.resourcesPath, "nodeodm.tar") : null,
        app?.isPackaged ? path.join(path.dirname(process.resourcesPath), "third_party", "nodeodm.tar") : null,
      ].filter(Boolean);

      for (const tar of tarPaths) {
        if (fs.existsSync(tar)) {
          log("info", `Loading NodeODM image from offline archive ${tar} (this may take 1-2 minutes)...`);
          updateStatus("nodeodm_loading", "Loading NodeODM image from offline archive (this may take 1-2 minutes)...");
          try {
            await runWithTimeout("docker", ["load", "-i", tar], 1800000);
            log("info", "NodeODM image loaded from tar");
            return true;
          } catch (e) {
            log("warn", `Failed to load NodeODM tar: ${e.message}`);
          }
        }
      }
      return false;
    },
    pullImage: async (image) => {
      throwIfCancelled(signal);
      log("info", `NodeODM image not found locally. Downloading ${image}...`);
      const endpoint = await run("docker", ["context", "inspect", "--format", "{{.Endpoints.docker.Host}}"]);
      const disk = fs.statfsSync(process.env.LOCALAPPDATA || os.homedir());
      const freeGb = (disk.bavail * disk.bsize) / 1e9;
      const lowDisk = freeGb < LOW_DISK_GB ? ` Only ${freeGb.toFixed(0)} GB is free on this drive; the download may not fit.` : "";
      updateStatus("nodeodm_pulling", `Downloading the reconstruction engine (first run only).${lowDisk}`);
      let lastUpdate = 0;
      await pullImage({
        endpoint,
        image,
        signal,
        digest: IMAGE_DIGESTS[image],
        onProgress: ({ downloaded, total, percent }) => {
          if (Date.now() - lastUpdate < 500) return;
          lastUpdate = Date.now();
          const gb = (n) => (n / 1e9).toFixed(2);
          updateStatus("nodeodm_pulling", (percent === null
            ? `Downloading the reconstruction engine: ${gb(downloaded)} GB so far.`
            : percent < 100
            ? `Downloading the reconstruction engine: ${gb(downloaded)} of ${gb(total)} GB.`
            : "Unpacking the reconstruction engine. This can take several minutes.") + lowDisk, percent);
        },
      });
      await run("docker", ["tag", `${parseImageRef(image).name}@${IMAGE_DIGESTS[image]}`, image]);
      log("info", `Successfully pulled ${image}`);
    },
    removeContainer: async (name) => {
      await run("docker", ["rm", "-f", name]);
    },
    hasNvidiaRuntime: async () => {
      try {
        const runtimes = await runWithTimeout("docker", ["info", "--format", "{{json .Runtimes}}"], 4000);
        return /nvidia/i.test(runtimes);
      } catch {
        return false;
      }
    },
    createContainer: async ({ image, gpu, args }) => {
      throwIfCancelled(signal);
      log("info", `Starting NodeODM container using ${image} (${gpu ? "GPU" : "CPU"})...`);
      updateStatus("nodeodm_starting", `Starting NodeODM container using ${image}...`);
      await run("docker", args);
    },
    waitReady: async ({ action }) => {
      updateStatus("nodeodm_waiting", "Waiting for the reconstruction engine to respond…");
      await waitForUrl(`${NODEODM_URL}/info`, action === "reused" ? NODEODM_REUSE_TIMEOUT_MS : NODEODM_TIMEOUT_MS, "NodeODM", signal);
      const info = await (await fetch(`${NODEODM_URL}/info`)).json().catch(() => null);
      if (!verifyNodeOdmInfo(info)) {
        throw new Error(`NodeODM container ready but returned invalid or incompatible version: ${JSON.stringify(info)}`);
      }
      log("info", `NodeODM is ready (version: ${info.version})`);
    },
  };

  const plan = await provisionNodeOdm(ops, {
    gpuPreferred: Boolean(readPrefs().gpu),
    cpuImage: PINNED_CPU_IMAGE,
    gpuImage: PINNED_GPU_IMAGE,
    containerName: "poseye-nodeodm",
  });
  log(
    "info",
    `NodeODM plan result: action=${plan.action}, image=${plan.image}, gpu=${plan.gpu}` +
    (plan.reason ? `, reason=${plan.reason}` : "")
  );
  return true;
}

/** Write to a temporary file beside the target, so a failed export never damages the file it would replace. */
async function saveStream(destination, body) {
  const partial = `${destination}.${process.pid}.part`;
  try {
    await pipeline(Readable.fromWeb(body), fs.createWriteStream(partial));
    await fs.promises.rename(partial, destination);
  } catch (err) {
    await fs.promises.rm(partial, { force: true });
    throw err;
  }
}

// ─── Python API ───────────────────────────────────────────────────────────────
function orchestratorMatches(data) {
  return Boolean(data && data.serviceId === "poseye-orchestrator" && data.orchestratorVersion === APP_VERSION);
}

function pythonCandidates() {
  const list = [];
  if (process.env.DT_PYTHON) list.push(process.env.DT_PYTHON);
  list.push(path.join(repoRoot(), ".venv", "Scripts", "python.exe"));
  for (const name of ["python", "python3", "py"]) {
    const found = findOnPath(name);
    if (found) list.push(found);
  }
  return [...new Set(list)];
}

function spawnOrFail(cmd, args, opts) {
  return new Promise((resolve, reject) => {
    let child;
    try {
      child = spawn(cmd, args, opts);
    } catch (err) {
      reject(err);
      return;
    }
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      child.removeListener("error", onError);
      child.removeListener("exit", onExit);
      resolve(child);
    }, 800);
    const onError = (err) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(err);
    };
    const onExit = (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(new Error(`${path.basename(cmd)} exited immediately (${code})`));
    };
    child.once("error", onError);
    child.once("exit", onExit);
  });
}

function wireApiLogs(child) {
  const noteProblem = (text) => {
    const marker = "posEye cannot start: ";
    const at = text.indexOf(marker);
    if (at !== -1) apiStartupProblem = text.slice(at + marker.length);
  };
  child.stdout?.on("data", (d) => {
    const text = d.toString().trim();
    if (text) log("api", text);
    if (text) noteProblem(text);
  });
  child.stderr?.on("data", (d) => {
    const text = d.toString().trim();
    if (text) log("api", text);
    if (text) noteProblem(text);
  });
  child.on("error", (e) => log("error", `API process error: ${e.message}`));
  child.on("close", (code) => {
    log(code === 0 ? "info" : "error", `API process exited with code ${code}`);
    if (apiProc !== child) return;
    apiProc = null;
    apiExited = true;
    if (apiReadyForSetup && !quitConfirmed) {
      apiReadyForSetup = false;
      updateStatus("api_error", "The processing service stopped unexpectedly. Select Retry setup to restart it. Finished projects are safe.");
    }
  });
}

async function probePython(cmd) {
  const base = path.basename(cmd).toLowerCase();
  const prefix = base === "py.exe" || base === "py" ? ["-3"] : [];
  try {
    await runWithTimeout(cmd, [...prefix, "-c", "import sys"], 8000);
    return prefix;
  } catch (err) {
    log("warn", `Skipping Python ${cmd}: ${err.message}`);
    return null;
  }
}

function isPosEyeProcess(name, cmd, port = API_PORT) {
  const normName = (name || "").toLowerCase();
  const normCmd = (cmd || "").toLowerCase();
  const portStr = String(port);
  return (
    normName.includes("poseye.orchestrator") ||
    normCmd.includes("poseye.orchestrator") ||
    normCmd.includes("orchestrator.main") ||
    (normCmd.includes("poseye") && normCmd.includes(portStr))
  );
}

async function killProcessOnPort(port) {
  if (process.platform !== "win32") return;
  try {
    const out = await run("powershell.exe", [
      "-NoProfile", "-Command",
      `$pids = (Get-NetTCPConnection -LocalPort ${port} -ErrorAction SilentlyContinue).OwningProcess; foreach ($p in $pids) { if ($p -and $p -ne 0) { $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $p" -ErrorAction SilentlyContinue; if ($proc) { Write-Output "$p|$($proc.Name)|$($proc.CommandLine)" } } }`
    ]);
    const lines = out.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
    for (const line of lines) {
      const [pidStr, procName, ...cmdParts] = line.split("|");
      const pid = pidStr?.trim();
      const name = (procName || "").trim();
      const cmd = cmdParts.join("|");
      if (!pid || pid === "0" || pid === String(process.pid)) continue;

      if (isPosEyeProcess(name, cmd, port)) {
        log("warn", `Terminating verified stale posEye orchestrator PID ${pid} (${name}) occupying port ${port}`);
        try {
          await run("taskkill.exe", ["/F", "/T", "/PID", pid]);
        } catch {}
      } else {
        log("error", `Port ${port} is occupied by an external non-posEye process PID ${pid} (${name}). Refusing to terminate foreign process.`);
      }
    }
  } catch (e) {
    log("warn", `Port reclaim notice for port ${port}: ${e.message}`);
  }
}

async function startApi() {
  apiExited = false;
  apiStartupProblem = "";
  if (await isPortInUse(API_PORT)) {
    // Check if port is already served by an orchestrator with our current session token
    try {
      const res = await fetch(`${API_BASE}/system/status`, {
        headers: { Authorization: `Bearer ${API_TOKEN}` },
        signal: AbortSignal.timeout(2000),
      });
      if (res.ok) {
        log("info", `Port ${API_PORT} in use by posEye orchestrator authenticated with current token — connecting`);
        return;
      }
    } catch {}

    // Otherwise it's a zombie from a previous session or mismatched token
    log("warn", `Port ${API_PORT} occupied by stale or unauthenticated process. Reclaiming port…`);
    await killProcessOnPort(API_PORT);
    await sleep(800);

    if (await isPortInUse(API_PORT)) {
      throw new Error(
        `Port ${API_PORT} remains occupied after cleanup. Please close the process using port ${API_PORT} or set DT_PORT.`
      );
    }
  }

  const jobsDir = path.join(app.getPath("userData"), "jobs");
  const bundledFfmpeg = ffmpegPath();
  const env = {
    ...process.env,
    DT_PORT: String(API_PORT),
    DT_API_TOKEN: API_TOKEN,
    DT_GRANT_TOKEN: GRANT_TOKEN,
    NODEODM_URL,
    FFMPEG_PATH: bundledFfmpeg || process.env.FFMPEG_PATH || "",
    ELECTRON_RESOURCES: process.resourcesPath || process.env.ELECTRON_RESOURCES || "",
    DT_JOBS_DIR: jobsDir,
    PYTHONUNBUFFERED: "1",
    PYTHONPATH: [
      path.join(repoRoot(), "apps", "orchestrator", "src"),
      path.join(repoRoot(), "apps", "pipeline", "src"),
      process.env.PYTHONPATH || "",
    ].filter(Boolean).join(path.delimiter),
  };

  const exeInfo = orchestratorExe();
  if (exeInfo) {
    log("info", `Starting orchestrator (packaged exe): ${exeInfo.cmd}`);
    try {
      apiProc = await spawnOrFail(exeInfo.cmd, exeInfo.args, { env, windowsHide: true });
      wireApiLogs(apiProc);
      return;
    } catch (err) {
      log("warn", `Packaged orchestrator failed to start (${err.message}); trying Python`);
      apiProc = null;
    }
  }

  let lastError = "no usable Python interpreter";
  for (const cmd of pythonCandidates()) {
    if (!fs.existsSync(cmd) && path.basename(cmd).toLowerCase() !== "py.exe") continue;
    const prefix = await probePython(cmd);
    if (!prefix) continue;
    log("info", `Starting orchestrator: ${cmd} ${prefix.join(" ")} -m orchestrator.main`);
    try {
      apiProc = await spawnOrFail(cmd, [...prefix, "-m", "orchestrator.main"], {
        cwd: path.join(repoRoot(), "apps", "orchestrator"),
        env,
        windowsHide: true,
      });
      wireApiLogs(apiProc);
      return;
    } catch (err) {
      lastError = err.message;
      log("warn", `Python spawn failed for ${cmd}: ${err.message}`);
      apiProc = null;
    }
  }
  throw new Error(
    `Orchestrator could not start (${lastError}). The project virtualenv may point at an inaccessible Python. ` +
    `Install Python 3.11+ or place posEye.Orchestrator.exe in third_party/.`
  );
}

async function waitForApi() {
  log("info", `Waiting for posEye orchestrator at ${API_BASE}/health…`);
  const start = Date.now();
  let lastError = "";
  while (Date.now() - start < STARTUP_TIMEOUT_MS) {
    if (apiExited) {
      throw new Error(apiStartupProblem || "The processing service exited during startup; see Logs for its output");
    }
    try {
      const res = await fetch(`${API_BASE}/health`);
      if (res.ok) {
        const data = await res.json();
        if (orchestratorMatches(data)) {
          log("info", `posEye orchestrator v${data.orchestratorVersion} is ready and verified`);
          return;
        }
        if (data && data.orchestratorVersion) {
          lastError = `version ${data.orchestratorVersion} does not match ${APP_VERSION}`;
        }
      }
    } catch (e) {
      lastError = e.message;
    }
    await sleep(400);
  }
  throw new Error(`Orchestrator failed to respond at ${API_BASE}/health after ${STARTUP_TIMEOUT_MS}ms: ${lastError}`);
}

// ─── Status management ────────────────────────────────────────────────────────
function updateStatus(phase, message, progress = null) {
  if (progress === null || phase !== startupStatus.phase) log("info", `[Status: ${phase}] ${message}`);
  startupStatus = { phase, message, progress };
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("app-status", startupStatus);
  }
}

// ─── Window ───────────────────────────────────────────────────────────────────
function createWindow() {
  const iconPath = resolveAppIcon();
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 600,
    backgroundColor: "#14181d",
    autoHideMenuBar: true,
    title: "posEye — 3D Drone Reconstruction",
    icon: iconPath,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      additionalArguments: [
        `--poseye-api-base=${API_BASE}`,
        `--poseye-api-token=${API_TOKEN}`,
        `--poseye-version=${APP_VERSION}`,
        `--poseye-packaged=${app.isPackaged}`,
      ],
    },
  });

  // Safe window open and navigation handling
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        openExternalSafely(url);
      }
    } catch {}
    return { action: "deny" };
  });

  mainWindow.webContents.on("will-navigate", (event, url) => {
    try {
      const parsed = new URL(url);
      const isAllowedApp = parsed.protocol === "poseye:" && parsed.hostname === "app";
      const isAllowedDev = !app.isPackaged && (parsed.origin === "http://127.0.0.1:5173" || parsed.origin === "http://localhost:5173");
      if (!isAllowedApp && !isAllowedDev) {
        event.preventDefault();
        if (parsed.protocol === "http:" || parsed.protocol === "https:") {
          openExternalSafely(url);
        }
      }
    } catch {}
  });

  mainWindow.webContents.session.on("will-download", (event, item) => {
    log("info", `Download started: ${item.getFilename()} (${item.getTotalBytes()} bytes)`);
  });

  if (!app.isPackaged) {
    mainWindow.loadURL("http://127.0.0.1:5173");
  } else {
    mainWindow.loadURL("poseye://app/index.html");
  }

  mainWindow.on("close", (event) => {
    if (quitConfirmed) return;
    event.preventDefault();
    void confirmQuit();
  });
  mainWindow.on("session-end", () => { quitConfirmed = true; });
  mainWindow.on("closed", () => { mainWindow = null; });
  let lastReload = 0;
  mainWindow.webContents.on("render-process-gone", (_event, { reason }) => {
    if (reason === "clean-exit" || quitConfirmed) return;
    writeCrashDump("renderer", reason);
    log("error", `The window's renderer stopped (${reason})`);
    if (Date.now() - lastReload > 30000) {
      lastReload = Date.now();
      mainWindow?.webContents.reload();
    }
  });
  mainWindow.webContents.on("did-fail-load", (e, errCode, errDesc) => {
    log("error", `Window load failed: ${errCode} ${errDesc}`);
  });
}

/** Quitting stops a running reconstruction, which has to begin again when resumed, so ask first. */
async function confirmQuit() {
  if (confirmQuit.open) return;
  confirmQuit.open = true;
  const request = { headers: { Authorization: `Bearer ${API_TOKEN}` } };
  try {
    // A job paused for GCPs survives a restart; every other unfinished job has to be resumed by hand.
    const finished = ["ready", "error", "cancelled", "interrupted", "awaiting_gcp"];
    const jobs = await fetch(`${API_BASE}/jobs`, { ...request, signal: AbortSignal.timeout(2000) }).then((r) => r.json()).catch(() => []);
    const running = Array.isArray(jobs) ? jobs.filter((job) => !finished.includes(job.stage)) : [];
    if (running.length) {
      const { response } = await dialog.showMessageBox(mainWindow, {
        type: "warning",
        buttons: ["Keep processing", "Stop and quit"],
        defaultId: 0,
        cancelId: 0,
        message: running.length === 1 ? `“${running[0].name}” is still processing.` : `${running.length} projects are still processing.`,
        detail: "Quitting stops the work. Prepared frames are kept, so you can resume later, but a running reconstruction would start from its beginning.",
      });
      if (response === 0) return;
      // Cancel first, or the engine would keep computing in Docker after posEye closes.
      await Promise.allSettled(running.map((job) =>
        fetch(`${API_BASE}/jobs/${job.id}/cancel`, { ...request, method: "POST", signal: AbortSignal.timeout(5000) })));
    }
    quitConfirmed = true;
    mainWindow?.close();
  } finally {
    confirmQuit.open = false;
  }
}

// ─── Background Service Initialization ────────────────────────────────────────
const setupEngine = createEngineSetup({
  provision: ({ signal } = {}) => ensureNodeOdm(signal).catch((err) => { throw explainEngineError(err); }),
  updateStatus,
  onError: (message) => log("warn", `Engine setup: ${message}`),
});

function initializeServices() {
  servicesPromise ||= startServices().finally(() => { servicesPromise = null; });
  return servicesPromise;
}

async function startServices() {
  const startupStart = Date.now();
  updateStatus("api", "Starting orchestrator backend…");

  // 1. Python orchestrator API
  try {
    await startApi();
    await waitForApi();
    log("info", `Orchestrator ready in ${Date.now() - startupStart}ms`);
    apiReadyForSetup = true;
    updateStatus("api_ready", "Orchestrator backend ready");
  } catch (e) {
    log("error", `Orchestrator startup failed: ${e.message}`);
    updateStatus("api_error", `The processing service could not start: ${e.message}`);
    return { ok: false, error: e.message };
  }

  // 2. Docker and NodeODM
  return setupEngine();
}

// ─── App lifecycle ────────────────────────────────────────────────────────────
function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function shouldAuthorizeLoopbackRequest(rawUrl, apiPort = API_PORT) {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "http:") return false;
    if (parsed.hostname !== "127.0.0.1" && parsed.hostname !== "localhost") return false;
    if (parsed.port !== String(apiPort)) return false;
    const path = parsed.pathname;
    return (
      path.startsWith("/jobs") ||
      path.startsWith("/system") ||
      path.startsWith("/health") ||
      path.startsWith("/docs") ||
      path.startsWith("/openapi.json")
    );
  } catch {
    return false;
  }
}

if (process.platform === "win32" && app?.setAppUserModelId) {
  app.setAppUserModelId("org.icarus.poseye");
}

const autostart = Boolean(app?.whenReady) && !process.env.POSEYE_SKIP_AUTOSTART;
if (autostart && !app.requestSingleInstanceLock()) {
  // A second copy would reclaim port 8765 by killing the first copy's orchestrator in the middle of a job.
  app.quit();
} else if (autostart) {
app.on("second-instance", () => {
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.focus();
});
app.whenReady().then(async () => {
  log("info", `posEye starting — Electron ${process.versions.electron}, Node ${process.versions.node}`);
  log("info", `Platform: ${process.platform} ${process.arch}`);

  // ── Application Protocol Handler ─────────────────────────────────────────
  protocol.handle("poseye", (request) => {
    try {
      const distDir = path.resolve(__dirname, "..", "dist");
      const result = resolveAppAssetPath(request.url, distDir);
      if (result.error) {
        log("warn", `Protocol access blocked: ${request.url} -> ${result.error}`);
        return new Response(result.error, { status: result.status || 403 });
      }
      return electronNet.fetch(pathToFileURL(result.filePath).toString());
    } catch (err) {
      log("error", `Protocol handler error: ${err.message}`);
      return new Response("Internal Server Error", { status: 500 });
    }
  });

  // ── Network Authorization Interceptor ────────────────────────────────────
  const { session } = electron;
  if (session?.defaultSession?.webRequest) {
    session.defaultSession.webRequest.onBeforeSendHeaders(
      { urls: [`http://127.0.0.1:${API_PORT}/*`, `http://localhost:${API_PORT}/*`] },
      (details, callback) => {
        const requestHeaders = details.requestHeaders || {};
        if (API_TOKEN && shouldAuthorizeLoopbackRequest(details.url, API_PORT)) {
          if (!requestHeaders["Authorization"] && !requestHeaders["authorization"]) {
            requestHeaders["Authorization"] = `Bearer ${API_TOKEN}`;
          }
        }
        callback({ requestHeaders });
      }
    );
  }

  // ── Sender validation helper ───────────────────────────────────────────────
  function isTrustedSender(e) {
    if (!mainWindow || mainWindow.isDestroyed()) return false;
    return validateSender(e, {
      targetWebContentsId: mainWindow.webContents.id,
      targetMainFrame: mainWindow.webContents.mainFrame,
      isPackaged: app.isPackaged,
    });
  }

  // Tell the engine which files the user chose, so it may read them. The engine
  // refuses paths it was not told about (see apps/orchestrator/import_paths.py).
  // Waits briefly for the engine, because the first probe follows the choice at once.
  async function grantImports(paths) {
    const list = (Array.isArray(paths) ? paths : []).filter((p) => typeof p === "string" && p.length > 0).slice(0, 100).filter((p) => {
      const ok = isGrantablePath(p);
      if (!ok) log("warn", `Refused to grant a file the import flow does not use: ${path.basename(p)}`);
      return ok;
    });
    if (list.length === 0) return { ok: true, granted: 0 };
    const deadline = Date.now() + 5000;
    let lastError = "engine not reachable";
    while (Date.now() < deadline) {
      try {
        const res = await fetch(`${API_BASE}/import-grants`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Grant-Token": GRANT_TOKEN },
          body: JSON.stringify({ paths: list }),
        });
        if (res.ok) return { ok: true, granted: list.length };
        lastError = `HTTP ${res.status}`;
        if (res.status < 500) break;
      } catch (err) {
        lastError = err.message;
      }
      await new Promise((r) => setTimeout(r, 300));
    }
    log("warn", `Could not record the file choice with the engine: ${lastError}`);
    return { ok: false, error: lastError };
  }

  // ── IPC Handlers ──────────────────────────────────────────────────────────
  ipcMain.handle("dialog:video", async (e) => {
    if (!isTrustedSender(e)) return null;
    const res = await dialog.showOpenDialog(mainWindow, {
      title: "Select drone video",
      filters: [{ name: "Video files", extensions: VIDEO_EXTENSIONS }],
      properties: ["openFile"],
    });
    const picked = res.canceled ? null : res.filePaths[0] || null;
    if (picked) await grantImports([picked]);
    return picked;
  });

  ipcMain.handle("grant:paths", async (e, paths) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    return grantImports(paths);
  });
  // Read-only: the three licence files shown at the bottom of Settings (see electron/licences.cjs).
  ipcMain.handle("licences:read", async (e, name) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    return readLicenceFile(name, {
      isPackaged: app.isPackaged,
      resourcesPath: process.resourcesPath,
      repoRoot: path.resolve(__dirname, "..", "..", ".."),
    });
  });
  ipcMain.handle("dialog:srt", async (e) => {
    if (!isTrustedSender(e)) return null;
    const res = await dialog.showOpenDialog(mainWindow, {
      title: "Select telemetry SRT file",
      filters: [{ name: "SRT telemetry", extensions: SRT_EXTENSIONS }],
      properties: ["openFile"],
    });
    const picked = res.canceled ? null : res.filePaths[0] || null;
    if (picked) await grantImports([picked]);
    return picked;
  });

  ipcMain.handle("dialog:gcp", async (e) => {
    if (!isTrustedSender(e)) return null;
    const res = await dialog.showOpenDialog(mainWindow, {
      title: "Select a file with marked points",
      filters: [{ name: "Marked points", extensions: GCP_EXTENSIONS }],
      properties: ["openFile"],
    });
    const picked = res.canceled ? null : res.filePaths[0] || null;
    if (picked) await grantImports([picked]);
    return picked;
  });

  // Opens a job's staged frames folder so the operator can tag GCPs in an external tool.
  ipcMain.handle("open:job-frames", async (e, jobId) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    const framesDir = jobFramesDir(path.join(app.getPath("userData"), "jobs"), jobId);
    if (!framesDir) return { ok: false, error: "Invalid job id" };
    if (!fs.existsSync(framesDir)) return { ok: false, error: "Staged frames folder not found" };
    const err = await shell.openPath(framesDir);
    return err ? { ok: false, error: err } : { ok: true };
  });

  ipcMain.handle("prefs:get", (e) => {
    if (!isTrustedSender(e)) return { gpu: true };
    return readPrefs();
  });

  ipcMain.handle("prefs:set", (e, partial) => {
    if (!isTrustedSender(e)) return { gpu: true };
    const next = {};
    if (partial && typeof partial.gpu === "boolean") next.gpu = partial.gpu;
    return writePrefs(next);
  });

  ipcMain.handle("asset:save", async (e, { jobId, asset, defaultFilename } = {}) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    if (!jobId || !asset) return { ok: false, error: "Missing parameters" };

    const safeAsset = path.basename(asset);
    // The renderer's suggested name is only a hint: keep just its final segment.
    const suggested = typeof defaultFilename === "string" ? path.basename(defaultFilename) : "";
    const saveName = suggested || safeAsset;
    const ext = path.extname(safeAsset).replace(/^\./, "");

    const res = await dialog.showSaveDialog(mainWindow, {
      title: `Save ${safeAsset}`,
      defaultPath: saveName,
      filters: ext ? [{ name: ext.toUpperCase(), extensions: [ext] }] : [{ name: "All Files", extensions: ["*"] }],
    });

    if (res.canceled || !res.filePath) {
      return { ok: false, canceled: true };
    }

    const destinationPath = res.filePath;

    try {
      const assetUrl = `${API_BASE}/jobs/${encodeURIComponent(jobId)}/assets/${encodeURIComponent(safeAsset)}`;
      const response = await fetch(assetUrl, {
        headers: {
          Authorization: `Bearer ${API_TOKEN}`,
        },
      });

      if (!response.ok) {
        throw new Error(`Orchestrator returned HTTP ${response.status}: ${response.statusText}`);
      }

      await saveStream(destinationPath, response.body);
      log("info", `Asset saved successfully to: ${destinationPath}`);
      return { ok: true, path: destinationPath };
    } catch (err) {
      log("error", `Failed to save asset ${safeAsset}: ${err.message}`);
      return { ok: false, error: err.message };
    }
  });

  ipcMain.handle("open:external", (e, url) => {
    if (!isTrustedSender(e)) return;
    if (typeof url !== "string") return;
    try {
      const parsed = new URL(url);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") {
        openExternalSafely(url);
      } else {
        log("warn", `Blocked opening external URL with protocol: ${parsed.protocol}`);
      }
    } catch (err) {
      log("warn", `Invalid URL passed to open:external: ${url}`);
    }
  });

  ipcMain.handle("get:logs", (e) => {
    if (!isTrustedSender(e)) return [];
    return appLog.slice(-200);
  });

  ipcMain.handle("get:status", (e) => {
    if (!isTrustedSender(e)) return null;
    return startupStatus;
  });

  ipcMain.handle("retry:engine-setup", (e) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    return apiReadyForSetup ? setupEngine() : initializeServices();
  });

  ipcMain.handle("cancel:engine-setup", (e) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    setupEngine.cancel();
    return { ok: true };
  });

  // Create UI window immediately without waiting for heavy background tasks
  createWindow();

  // Kick off background service setup without blocking window display
  initializeServices().catch((err) => {
    log("error", `Background services initialization error: ${err.message}`);
  });
});

// ── Shutdown ─────────────────────────────────────────────────────────────────
app.on("will-quit", () => {
  log("info", "Shutting down…");
  if (apiProc && !apiProc.killed) {
    log("info", "Stopping orchestrator process tree");
    try {
      if (process.platform === "win32" && apiProc.pid) {
        // Synchronous: a kill still running when Electron exits leaves the backend holding its port and .exe.
        execFileSync("taskkill.exe", ["/F", "/T", "/PID", String(apiProc.pid)], { timeout: 5000, windowsHide: true, stdio: "ignore" });
      } else {
        apiProc.kill("SIGTERM");
      }
    } catch {}
  }
  // External Docker/NodeODM services are not terminated by posEye
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});

app.on("activate", () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow();
});
}

// ── Crash Telemetry ──────────────────────────────────────────────────────────
/**
 * Returns the path to the crash log file. Falls back to os.tmpdir() when
 * running outside Electron (e.g. unit tests).
 */
function getCrashLogPath() {
  try {
    const { app } = require('electron');
    return require('node:path').join(app.getPath('userData'), 'crash.log');
  } catch {
    return require('node:path').join(require('node:os').tmpdir(), 'poseye-crash.log');
  }
}

/**
 * Writes a crash entry to the crash log. Redacts Bearer tokens before writing
 * to prevent credential leakage in log files.
 */
function writeCrashDump(source, message) {
  try {
    const sanitized = String(message).replace(/Bearer [A-Za-z0-9._~+/\\-]+=*/g, 'Bearer [REDACTED]');
    const entry = `[CRASH:${source}] ${new Date().toISOString()} ${sanitized}\n`;
    require('node:fs').appendFileSync(getCrashLogPath(), entry, 'utf8');
    console.error(`[posEye:ERROR] Crash intercepted (${source}): ${sanitized}`);
  } catch {
    // Best-effort: never throw from crash handler
  }
}


module.exports = {
  PINNED_NODEODM_VERSION,
  PINNED_CPU_IMAGE,
  PINNED_GPU_IMAGE,
  PINNED_IMAGE,
  validateSender,
  jobFramesDir,
  resolveAppAssetPath,
  verifyNodeOdmInfo,
  evaluateContainerCompatibility,
  isPortInUse,
  saveStream,
  ensureNodeOdm,
  planNodeOdm,
  isPosEyeManaged,
  buildDockerRunArgs,
  shouldAuthorizeLoopbackRequest,
  isPosEyeProcess,
  writeCrashDump,
  getCrashLogPath,
};
