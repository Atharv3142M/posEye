const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

function load(file) {
  const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils", file)], bundle: true, write: false, format: "cjs" });
  const mod = { exports: {} };
  new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
  return mod.exports;
}

const { crsLabel } = load("map.ts");

test("the map names the project's EPSG code and unit", () => {
  assert.equal(crsLabel({ name: "WGS 84 / UTM zone 52N", epsg: 32652, unit: "metre" }), "EPSG:32652, m");
});

test("a system without an EPSG code is named, not blank", () => {
  assert.equal(crsLabel({ name: "Local grid", epsg: null, unit: "metre" }), "Local grid, m");
  assert.equal(crsLabel({ name: null, epsg: null, unit: "metre" }), "unnamed system, m");
});
