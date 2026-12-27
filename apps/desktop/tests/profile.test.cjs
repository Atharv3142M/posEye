const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/profile.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { defaultInterval, heightRange, ticks, profilePath, profileCsv, along, nearestSample } = mod.exports;

test("the first contour spacing keeps the lines countable", () => {
  assert.equal(defaultInterval(104, 136), 2);
  assert.equal(defaultInterval(100, 100.1), 0.25);
  assert.equal(defaultInterval(0, 5000), 100);
});

test("the profile's line breaks where there is no height, and lone heights stay visible", () => {
  const id = (v) => v;
  assert.equal(profilePath([1, 2, null, 3, null, 4, 5], id, id), "M0.0 1.0L1.0 2.0M3.0 3.0h0.1M5.0 4.0L6.0 5.0");
  assert.equal(profilePath([null, null], id, id), "");
});

test("the height range covers both files and ignores gaps", () => {
  assert.deepEqual(heightRange({ dsm: [5, null, 9], dtm: [4, null, 6] }), [4, 9]);
  assert.deepEqual(heightRange({ dsm: null, dtm: [0] }), [0, 0]);
  assert.equal(heightRange({ dsm: [null], dtm: null }), null);
});

test("axis marks are round numbers inside the range", () => {
  assert.deepEqual(ticks(101.3, 138.9, 4), [110, 120, 130]);
  assert.deepEqual(ticks(0, 120, 6), [0, 20, 40, 60, 80, 100, 120]);
  assert.deepEqual(ticks(-0.05, 0.05, 2), [-0.05, 0, 0.05]);
});

test("the table holds position and heights of every sample, empty where there is none", () => {
  const csv = profileCsv({ length: 5, distance: [0, 2.5, 5], dsm: [10, null, 12.3456], dtm: null }, [[100, 200], [103, 204]], 32652);
  assert.equal(csv, "distance_m,easting_epsg32652,northing_epsg32652,surface_m,ground_m\r\n0.000,100.000,200.000,10.000,\r\n2.500,101.500,202.000,,\r\n5.000,103.000,204.000,12.346,\r\n");
});

test("places along a line follow its corners", () => {
  const line = [[0, 0], [3, 4], [3, 14]]; // 5 m, then 10 m
  assert.deepEqual([0, 1 / 6, 1 / 3, 2 / 3, 1].map((share) => along(line, share).map((v) => +v.toFixed(9))), [[0, 0], [1.5, 2], [3, 4], [3, 9], [3, 14]]);
});

test("the nearest sample is found although samples are unevenly spaced", () => {
  const distance = [0, 1, 1.1, 5, 9];
  assert.deepEqual([-3, 0.4, 0.6, 1.06, 3, 3.1, 8, 99].map((at) => nearestSample(distance, at)), [0, 0, 1, 2, 2, 3, 4, 4]);
});
