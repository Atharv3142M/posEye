const { contextBridge, ipcRenderer, webUtils } = require("electron");

// Synchronously hydrate environment from process.argv injected by Electron main process
const envData = {
  apiBase: "http://127.0.0.1:8765",
  apiToken: "",
  version: "unknown",
  isPackaged: false,
};

if (Array.isArray(process.argv)) {
  for (const arg of process.argv) {
    if (typeof arg === "string") {
      if (arg.startsWith("--poseye-api-base=")) envData.apiBase = arg.slice(18);
      else if (arg.startsWith("--poseye-api-token=")) envData.apiToken = arg.slice(19);
      else if (arg.startsWith("--poseye-version=")) envData.version = arg.slice(17);
      else if (arg.startsWith("--poseye-packaged=")) envData.isPackaged = arg.slice(18) === "true";
    }
  }
}

contextBridge.exposeInMainWorld("dt", {
  // File dialogs
  pickVideo:    () => ipcRenderer.invoke("dialog:video"),
  pickSrt:      () => ipcRenderer.invoke("dialog:srt"),
  pickGcp:      () => ipcRenderer.invoke("dialog:gcp"),
  openJobFrames: (jobId) => ipcRenderer.invoke("open:job-frames", jobId),

  // Environment / config - instant synchronous access with zero race conditions
  env:          () => Promise.resolve(envData),
  envSync:      () => envData,

  // File utilities
  saveAsset:    (opts) => ipcRenderer.invoke("asset:save", opts),
  pathForFile:  (file) => webUtils.getPathForFile(file),
  grantImports: (paths) => ipcRenderer.invoke("grant:paths", paths),
  readLicence:  (name) => ipcRenderer.invoke("licences:read", name),

  // Shell
  openExternal: (url) => ipcRenderer.invoke("open:external", url),

  // Backend control
  getLogs:      () => ipcRenderer.invoke("get:logs"),
  getStatus:    () => ipcRenderer.invoke("get:status"),
  retryEngineSetup: () => ipcRenderer.invoke("retry:engine-setup"),
  cancelEngineSetup: () => ipcRenderer.invoke("cancel:engine-setup"),
  getPrefs:     () => ipcRenderer.invoke("prefs:get"),
  setPrefs:     (partial) => ipcRenderer.invoke("prefs:set", partial),

  // Electron → renderer push events
  // Usage: window.dt.onAppLog(entry => { ... })
  onAppLog:     (callback) => {
    const handler = (_event, entry) => callback(entry);
    ipcRenderer.on("app-log", handler);
    return () => ipcRenderer.removeListener("app-log", handler);
  },
  onAppStatus:  (callback) => {
    const handler = (_event, status) => callback(status);
    ipcRenderer.on("app-status", handler);
    return () => ipcRenderer.removeListener("app-status", handler);
  },
});
