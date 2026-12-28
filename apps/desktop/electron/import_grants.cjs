// Which files the renderer may ask the engine to read. Only the file dialogs and the window's
// drop handler grant files, and both produce absolute paths to regular files with these extensions.
const fs = require("node:fs");
const path = require("node:path");

// Video: the dialog filter in main.cjs (dialog:video) plus the drop filter in NewProject.tsx.
// Telemetry: .srt. Marked GCP points: .txt (dialog:gcp).
const GRANTABLE_EXTENSIONS = new Set([".mp4", ".mov", ".mkv", ".avi", ".m4v", ".mts", ".mp2t", ".srt", ".txt"]);

function isGrantablePath(candidate, statSync = fs.statSync) {
  if (typeof candidate !== "string" || !path.isAbsolute(candidate)) return false;
  if (!GRANTABLE_EXTENSIONS.has(path.extname(candidate).toLowerCase())) return false;
  try {
    return statSync(candidate).isFile();
  } catch {
    return false;
  }
}

module.exports = { GRANTABLE_EXTENSIONS, isGrantablePath };
