"use strict";

/**
 * IPC handler registrations for the renderer. main.cjs passes in the Electron objects and
 * the shared state these handlers need, so this module loads without Electron.
 * Every handler checks its sender (isTrustedSender) before doing anything.
 */
const path = require("node:path");
const fs = require("node:fs");
const { readLicenceFile } = require("./licences.cjs");
const { VIDEO_EXTENSIONS, SRT_EXTENSIONS, GCP_EXTENSIONS } = require("./import_grants.cjs");

/** Staged frames folder of a job, or null for anything that is not a plain orchestrator job id. */
function jobFramesDir(jobsDir, jobId) {
  if (typeof jobId !== "string" || !/^[a-f0-9]{12}$/.test(jobId)) return null;
  return path.join(jobsDir, jobId, "extract", "frames");
}

function registerIpcHandlers(deps) {
  const {
    ipcMain, dialog, shell, app, getMainWindow, isTrustedSender, grantImports, log,
    openExternalSafely, readPrefs, writePrefs, appLog, getStartupStatus, isApiReadyForSetup,
    setupEngine, initializeServices, saveStream, API_BASE, API_TOKEN,
  } = deps;

  // ── IPC Handlers ──────────────────────────────────────────────────────────
  ipcMain.handle("dialog:video", async (e) => {
    if (!isTrustedSender(e)) return null;
    const res = await dialog.showOpenDialog(getMainWindow(), {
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
    const res = await dialog.showOpenDialog(getMainWindow(), {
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
    const res = await dialog.showOpenDialog(getMainWindow(), {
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

    const res = await dialog.showSaveDialog(getMainWindow(), {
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
    return getStartupStatus();
  });

  ipcMain.handle("retry:engine-setup", (e) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    return isApiReadyForSetup() ? setupEngine() : initializeServices();
  });

  ipcMain.handle("cancel:engine-setup", (e) => {
    if (!isTrustedSender(e)) return { ok: false, error: "Unauthorized" };
    setupEngine.cancel();
    return { ok: true };
  });
}

module.exports = { registerIpcHandlers, jobFramesDir };
