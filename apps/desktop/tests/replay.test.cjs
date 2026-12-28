const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/replay.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { nearestRow, stepKept, rowSelection, formatReplayTime } = mod.exports;

const row = (timeS, outcome, extra = {}) => ({ index: null, timeS, outcome, reason: "", sharpness: null, movement: null, name: null, gps: null, solved: null, height: null, ...extra });
const rows = [
  row(0, "kept", { name: "image_000001.jpg", solved: [1, 2], gps: [1, 2] }),
  row(1, "blurred", { gps: [3, 4] }),
  row(2, "little-movement", { gps: [5, 6] }),
  row(3, "kept", { name: "image_000002.jpg", solved: [7, 8] }),
  row(4, "unreadable"),
];

test("the row nearest a time is found, and a time past the end gives the last row", () => {
  assert.equal(nearestRow(rows, 1.4).timeS, 1);
  assert.equal(nearestRow(rows, 1.6).timeS, 2);
  assert.equal(nearestRow(rows, 99).timeS, 4);
  assert.equal(nearestRow([], 1), null);
});

test("stepping skips dropped frames and wraps at both ends", () => {
  assert.equal(stepKept(rows, rows[0], 1).name, "image_000002.jpg");
  assert.equal(stepKept(rows, rows[3], 1).name, "image_000001.jpg");
  assert.equal(stepKept(rows, rows[0], -1).name, "image_000002.jpg");
  assert.equal(stepKept(rows, null, 1).name, "image_000001.jpg");
  assert.equal(stepKept([row(0, "blurred")], null, 1), null);
});

test("a kept frame selects its picture's camera, a dropped frame selects its place, and a row with no position selects nothing", () => {
  assert.deepEqual(rowSelection(rows[0]), { frame: "image_000001.jpg" });
  assert.deepEqual(rowSelection(rows[1]), { at: [3, 4] });
  assert.equal(rowSelection(rows[4]), null);
  assert.equal(rowSelection(null), null);
  assert.deepEqual(rowSelection(row(0, "kept", { name: "x.jpg", gps: [9, 9] })), { at: [9, 9] }, "a kept frame without a camera falls back to its place");
});

test("times read as minutes and seconds", () => {
  assert.equal(formatReplayTime(5.24), "0:05.2");
  assert.equal(formatReplayTime(65), "1:05.0");
  assert.equal(formatReplayTime(null), "—");
});
