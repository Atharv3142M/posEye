const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

function load(file) {
  const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer", file)], bundle: true, write: false, format: "cjs", platform: "node", logLevel: "silent" });
  const mod = { exports: {} };
  new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
  return mod.exports;
}

test("a duration never shows 60 seconds", () => {
  const { formatDuration } = load("api.ts");
  assert.equal(formatDuration(299.5), "5m 0s");
  assert.equal(formatDuration(299.6), "5m 0s");
  assert.equal(formatDuration(258.19), "4m 18s");
  assert.equal(formatDuration(59.6), "1m 0s");
});

test("short, hour and missing durations", () => {
  const { formatDuration } = load("api.ts");
  assert.equal(formatDuration(0.4), "< 1s");
  assert.equal(formatDuration(45), "45s");
  assert.equal(formatDuration(3600 + 59.6), "1h 1m 0s");
  assert.equal(formatDuration(null), "—");
});
