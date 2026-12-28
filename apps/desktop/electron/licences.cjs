/**
 * Read-only access to the three licence files shown in Settings.
 * Only the names in LICENCE_FILES can be read; anything else is refused.
 */
"use strict";

const fs = require("node:fs");
const path = require("node:path");

// name shown to the renderer -> where the file sits in a packaged install and in the repository
const LICENCE_FILES = Object.freeze({
  "LICENSE.txt": Object.freeze({
    packaged: "LICENSE.txt",
    dev: "LICENSE",
  }),
  "THIRD_PARTY_NOTICES.md": Object.freeze({
    packaged: "THIRD_PARTY_NOTICES.md",
    dev: "THIRD_PARTY_NOTICES.md",
  }),
  "ffmpeg-notices/README.txt": Object.freeze({
    packaged: path.join("ffmpeg-notices", "README.txt"),
    dev: path.join("third_party", "ffmpeg-notices", "README.txt"),
  }),
});

const MAX_BYTES = 2 * 1024 * 1024;

/** Resolve an allowlisted name to an absolute path, or null when the name is not allowed. */
function licenceFilePath(name, { isPackaged, resourcesPath, repoRoot }) {
  if (typeof name !== "string" || !Object.prototype.hasOwnProperty.call(LICENCE_FILES, name)) return null;
  const entry = LICENCE_FILES[name];
  return isPackaged ? path.join(resourcesPath, entry.packaged) : path.join(repoRoot, entry.dev);
}

/** Read an allowlisted licence file as text. Never throws. */
async function readLicenceFile(name, options) {
  const file = licenceFilePath(name, options);
  if (!file) return { ok: false, error: "Unknown licence file" };
  try {
    const stat = await fs.promises.stat(file);
    if (!stat.isFile() || stat.size > MAX_BYTES) return { ok: false, error: "Licence file is missing or too large" };
    return { ok: true, text: await fs.promises.readFile(file, "utf8") };
  } catch {
    return { ok: false, error: "Licence file is missing" };
  }
}

module.exports = { LICENCE_FILES, licenceFilePath, readLicenceFile };
