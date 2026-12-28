const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { isGrantablePath } = require("../electron/import_grants.cjs");

const dir = fs.mkdtempSync(path.join(os.tmpdir(), "poseye-grant-"));
const file = (name) => {
  const p = path.join(dir, name);
  fs.writeFileSync(p, "x");
  return p;
};

test("grants an existing absolute video, telemetry or marked-points file", () => {
  assert.equal(isGrantablePath(file("DJI_0007.MP4")), true, "upper-case extension is accepted");
  assert.equal(isGrantablePath(file("flight.srt")), true);
  assert.equal(isGrantablePath(file("marks.txt")), true);
  assert.equal(isGrantablePath(file("clip.mov")), true);
});

test("refuses relative paths, which a drop without a real path falls back to", () => {
  file("relative.mp4");
  assert.equal(isGrantablePath("relative.mp4"), false);
  assert.equal(isGrantablePath(path.join("..", "x.mp4")), false);
});

test("refuses extensions the import flow never reads", () => {
  assert.equal(isGrantablePath(file("notes.js")), false);
  assert.equal(isGrantablePath(file("tool.exe")), false);
  assert.equal(isGrantablePath(file("noextension")), false);
});

test("refuses directories and missing files even when the name looks right", () => {
  const folder = path.join(dir, "folder.mp4");
  fs.mkdirSync(folder);
  assert.equal(isGrantablePath(folder), false);
  assert.equal(isGrantablePath(path.join(dir, "missing.mp4")), false);
});

test("refuses non-string input", () => {
  assert.equal(isGrantablePath(undefined), false);
  assert.equal(isGrantablePath(42), false);
  assert.equal(isGrantablePath(null), false);
});

test("every extension a file picker offers is granted", () => {
  const { VIDEO_EXTENSIONS, SRT_EXTENSIONS, GCP_EXTENSIONS, GRANTABLE_EXTENSIONS } = require("../electron/import_grants.cjs");
  for (const ext of [...VIDEO_EXTENSIONS, ...SRT_EXTENSIONS, ...GCP_EXTENSIONS]) {
    assert.equal(GRANTABLE_EXTENSIONS.has(`.${ext}`), true, `.${ext} is offered by a picker but not granted`);
  }
});
