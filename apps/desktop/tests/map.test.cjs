const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/map.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { mapExtent, stepFrame, framePosition, formatPosition, formatPixelSize, northStatement, viewTarget, modelShift, contourLayer, heightZoom, heightStatement } = mod.exports;
const heights = { dsm: null, dtm: null, problems: {}, colors: [], low: 0, high: 1, droneAltitude: null };

const frame = (name, gps, solved) => ({ name, timeS: null, gps, solved, offsetM: null });
const frames = [frame("a", [1, 2], [5, 6]), frame("b", null, null), frame("c", [9, -3], null)];

test("the map opens on everything it draws, and the picture hangs down from its top left corner", () => {
  const ortho = { width: 100, height: 200, pixelWidth: 0.5, pixelHeight: 0.5, left: 0, top: 50, tileSize: 256, levels: 0 };
  assert.deepEqual(mapExtent({ orthophoto: ortho, track: [[[-4, 0], [70, 1]]], frames, heights }), [[-4, -50], [70, 50]]);
  assert.deepEqual(mapExtent({ orthophoto: null, track: [], frames, heights }), [[1, -3], [9, 6]]);
  const dsm = { cell: 1, left: -20, right: 5, bottom: -30, top: 90 };
  assert.deepEqual(mapExtent({ orthophoto: null, track: [], frames, heights: { ...heights, dsm } }), [[-20, -30], [9, 90]]);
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

test("the 3D view goes into a placed camera, and to the ground below where only GPS is known", () => {
  const camera = { ...frames[0], height: 153, headingDeg: 78, pitchDeg: -29 };
  assert.deepEqual(viewTarget([camera], { frame: "a" }), { at: [5, 6], height: 153, headingDeg: 78, pitchDeg: -29 });
  assert.deepEqual(viewTarget(frames, { frame: "c" }), { at: [9, -3] });
  assert.equal(viewTarget(frames, { frame: "b" }), null, "nothing says where this frame was");
  assert.deepEqual(viewTarget(frames, { at: [1, 2], height: 4 }), { at: [1, 2], height: 4 });
});

test("map and model are linked only when the model then lies on the map", () => {
  const ortho = { width: 100, height: 100, pixelWidth: 1, pixelHeight: 1, left: 476000, top: 4046100, tileSize: 256, levels: 0 };
  const data = { orthophoto: ortho, track: [], frames: [], heights, modelOffset: [476050, 4046050] };
  assert.deepEqual(modelShift(data, [10, -10]), [476050, 4046050]);
  assert.deepEqual(modelShift(data, [476060, 4046040]), [0, 0], "a model that already holds the project's coordinates");
  assert.equal(modelShift({ ...data, modelOffset: [0, 0] }, [10, -10]), null);
  assert.equal(modelShift({ ...data, modelOffset: null }, [10, -10]), null);
});

test("height tiles are never asked for finer than the file's own cells", () => {
  assert.equal(heightZoom(5, 0.05, 0.05), 5);
  assert.equal(heightZoom(5, 0.049999, 0.0500001), 5, "a hair of difference costs no detail");
  assert.equal(heightZoom(5, 0.02, 0.05), 3, "2 cm picture, 5 cm heights: a tile pixel covers 8 cm");
  assert.equal(heightZoom(5, 0.08, 0.02), 7);
});

test("heights are called elevations only as far as the evidence goes", () => {
  assert.match(heightStatement({ ...heights, droneAltitude: true }, true), /control points/);
  assert.match(heightStatement({ ...heights, droneAltitude: true }, false), /tens of metres/);
  assert.match(heightStatement({ ...heights, droneAltitude: false }, false), /not elevations/);
  assert.match(heightStatement(heights, false), /not recorded/);
});

test("contours follow the heights on show, else the ground", () => {
  const area = {};
  assert.equal(contourLayer({ ...heights, dsm: area, dtm: area }, "dsm"), "dsm");
  assert.equal(contourLayer({ ...heights, dsm: area, dtm: area }, "ortho"), "dtm");
  assert.equal(contourLayer({ ...heights, dsm: area }, "none"), "dsm");
  assert.equal(contourLayer(heights, "ortho"), null);
});
