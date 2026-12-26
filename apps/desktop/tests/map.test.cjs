const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/map.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { mapExtent, stepFrame, framePosition, formatPosition, formatPixelSize, northStatement } = mod.exports;

const frame = (name, gps, solved) => ({ name, timeS: null, gps, solved, offsetM: null });
const frames = [frame("a", [1, 2], [5, 6]), frame("b", null, null), frame("c", [9, -3], null)];

test("the map opens on everything it draws, and the picture hangs down from its top left corner", () => {
  const ortho = { width: 100, height: 200, pixelWidth: 0.5, pixelHeight: 0.5, left: 0, top: 50, tileSize: 256, levels: 0 };
  assert.deepEqual(mapExtent({ orthophoto: ortho, track: [[[-4, 0], [70, 1]]], frames }), [[-4, -50], [70, 50]]);
  assert.deepEqual(mapExtent({ orthophoto: null, track: [], frames }), [[1, -3], [9, 6]]);
});

test("stepping through frames skips those without any position and wraps", () => {
  assert.equal(stepFrame(frames, null, 1), "a");
  assert.equal(stepFrame(frames, null, -1), "c");
  assert.equal(stepFrame(frames, "a", 1), "c");
  assert.equal(stepFrame(frames, "c", 1), "a");
  assert.equal(stepFrame([frames[1]], null, 1), null);
  assert.deepEqual(framePosition(frames[0]), [5, 6], "the engine's position goes before GPS");
});

test("units are named as they are, never assumed to be metres", () => {
  assert.equal(formatPosition([1, 2.345], "metre").replaceAll("\u00a0", " "), "E 1.00, N 2.35 m");
  assert.match(formatPosition([1, 2], "US survey foot"), /US survey foot$/);
  assert.equal(formatPixelSize(0.05, "metre", 1), "5.0 cm");
  assert.equal(formatPixelSize(0.2, "US survey foot", 0.3048), "0.200 US survey foot");
  assert.match(northStatement(1.24), /1\.2° clockwise/);
  assert.match(northStatement(-1.24), /1\.2° anticlockwise/);
  assert.match(northStatement(0), /also true north/);
});
