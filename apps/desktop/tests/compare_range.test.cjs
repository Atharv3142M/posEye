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

const { comparisonRanges } = load("height-range.ts");

test("a shared range covers both surfaces, so one colour means one height", () => {
  const r = comparisonRanges({ low: 100.3, high: 116.4 }, { low: 100.6, high: 116.7 }, true);
  assert.deepEqual(r.earlier, { low: 100.3, high: 116.7 });
  assert.deepEqual(r.later, { low: 100.3, high: 116.7 });
});

test("separate ranges stay separate when asked", () => {
  const r = comparisonRanges({ low: 100.3, high: 116.4 }, { low: 100.6, high: 116.7 }, false);
  assert.deepEqual(r.earlier, { low: 100.3, high: 116.4 });
  assert.deepEqual(r.later, { low: 100.6, high: 116.7 });
});
