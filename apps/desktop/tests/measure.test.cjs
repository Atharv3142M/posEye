const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/measure.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { formatLength, formatArea, headline, measuredRows } = mod.exports;

test("sizes change unit when they get large", () => {
  assert.deepEqual([0.5, 9999.99, 12345.6].map(formatLength), ["0.50 m", "9,999.99 m", "12.346 km"]);
  assert.deepEqual([1200, 25000].map(formatArea), ["1,200.00 m²", "2.5000 ha"]);
});

test("each kind shows its own numbers, and says when one is not known", () => {
  const line = { lengthM: 40, dsm: { lengthM: 44.5, missing: 0 }, dtm: { lengthM: null, missing: 0.123 } };
  assert.deepEqual(measuredRows("line", line), [["Length", "40.00 m"], ["Along the surface", "44.50 m"], ["Along the ground", "Not known: 12% has no heights"]]);
  assert.equal(headline({ type: "line", measured: line }), "40.00 m");
  assert.deepEqual(measuredRows("area", { areaM2: 1200, perimeterM: 140, dsm: null, dtm: null }), [["Area", "1,200.00 m²"], ["Perimeter", "140.00 m"]]);
  assert.deepEqual(measuredRows("note", { dsm: { heightM: 3 }, dtm: { heightM: null } }), [["Surface", "3.00 m"], ["Ground", "No height here"]]);
  assert.equal(headline({ type: "note", measured: { dsm: null, dtm: null } }), "");
});

test("a withheld length or area says so instead of showing a number or failing", () => {
  const line = { lengthM: undefined, dsm: null, dtm: null };
  assert.equal(headline({ type: "line", measured: line, withheld: ["distance"] }), "Withheld");
  assert.deepEqual(measuredRows("line", line, ["distance"]), []);
  assert.equal(headline({ type: "area", measured: {}, withheld: ["area", "volume"] }), "Withheld");
  assert.deepEqual(measuredRows("area", {}, ["area"]), []);
  assert.equal(headline({ type: "line", measured: { lengthM: 40 }, withheld: ["area"] }), "40.00 m", "only the withheld kind is hidden");
});
