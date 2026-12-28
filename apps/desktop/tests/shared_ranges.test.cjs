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
const { activeJobs, progressText } = load("active-jobs.ts");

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

test("only unfinished jobs are shown in the indicator", () => {
  const jobs = [
    { id: "a", name: "A", stage: "reconstructing", percent: 40, message: "" },
    { id: "b", name: "B", stage: "ready", percent: 100, message: "" },
    { id: "c", name: "C", stage: "queued", percent: 0, message: "" },
    { id: "d", name: "D", stage: "error", percent: 12, message: "" },
  ];
  assert.deepEqual(activeJobs(jobs).map((j) => j.id), ["a", "c"]);
});

test("progress is shown as a whole percent within 0 to 100", () => {
  assert.equal(progressText(41.6), "42%");
  assert.equal(progressText(120), "100%");
  assert.equal(progressText(-3), "0%");
  assert.equal(progressText(null), null);
});
