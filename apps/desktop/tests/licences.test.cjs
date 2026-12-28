const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const { LICENCE_FILES, licenceFilePath, readLicenceFile } = require("../electron/licences.cjs");

const repoRoot = path.resolve(__dirname, "..", "..", "..");
const packagedOpts = { isPackaged: true, resourcesPath: "/app/resources", repoRoot };
const devOpts = { isPackaged: false, resourcesPath: "/unused", repoRoot };

test("licences: exactly the three files are on the allowlist", () => {
  assert.deepEqual(Object.keys(LICENCE_FILES).sort(), [
    "LICENSE.txt",
    "THIRD_PARTY_NOTICES.md",
    "ffmpeg-notices/README.txt",
  ]);
});

test("licences: names outside the allowlist resolve to nothing", () => {
  for (const name of ["../package.json", "/etc/passwd", "LICENSE", "", undefined, null, 42, "__proto__", "constructor"]) {
    assert.equal(licenceFilePath(name, packagedOpts), null, `should refuse ${String(name)}`);
  }
});

test("licences: packaged paths are under resources", () => {
  assert.equal(licenceFilePath("LICENSE.txt", packagedOpts), path.join("/app/resources", "LICENSE.txt"));
  assert.equal(
    licenceFilePath("ffmpeg-notices/README.txt", packagedOpts),
    path.join("/app/resources", "ffmpeg-notices", "README.txt"),
  );
});

test("licences: dev paths come from the repository", () => {
  assert.equal(licenceFilePath("LICENSE.txt", devOpts), path.join(repoRoot, "LICENSE"));
  assert.equal(
    licenceFilePath("ffmpeg-notices/README.txt", devOpts),
    path.join(repoRoot, "third_party", "ffmpeg-notices", "README.txt"),
  );
});

test("licences: the dev files exist in the repository", () => {
  for (const name of Object.keys(LICENCE_FILES)) {
    const file = licenceFilePath(name, devOpts);
    assert.ok(fs.existsSync(file), `${name} should exist at ${file}`);
  }
});

test("licences: reading a refused name returns an error and never touches the disk", async () => {
  const res = await readLicenceFile("../apps/desktop/package.json", devOpts);
  assert.equal(res.ok, false);
  assert.equal(res.error, "Unknown licence file");
});

test("licences: reading an allowlisted file returns its text", async () => {
  const res = await readLicenceFile("THIRD_PARTY_NOTICES.md", devOpts);
  assert.equal(res.ok, true);
  assert.ok(res.text.length > 0);
});

test("licences: a missing file is reported, not thrown", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "poseye-lic-"));
  try {
    const res = await readLicenceFile("LICENSE.txt", { isPackaged: true, resourcesPath: dir, repoRoot });
    assert.equal(res.ok, false);
    assert.equal(res.error, "Licence file is missing");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test("licences: an oversized file is refused", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "poseye-lic-"));
  try {
    fs.writeFileSync(path.join(dir, "LICENSE.txt"), Buffer.alloc(2 * 1024 * 1024 + 1, 0x61));
    const res = await readLicenceFile("LICENSE.txt", { isPackaged: true, resourcesPath: dir, repoRoot });
    assert.equal(res.ok, false);
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
