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

const { eligibilityRows, statusLabel } = load("eligibility.ts");
const { clampInspectorWidth, widthAfterKey, INSPECTOR_MIN, INSPECTOR_MAX, INSPECTOR_DEFAULT } = load("inspector-width.ts");

test("each measurement kind gets its own row and a plain status", () => {
  const rows = eligibilityRows({
    overall: "georeferenced-unverified",
    measurements: { distance: "georeferenced-unverified", area: "relative", volume: "invalid" },
    reasons: [],
  });
  assert.deepEqual(rows.map((r) => r.label), ["Distance", "Area", "Volume"]);
  assert.equal(rows[0].status, "Placed on Earth, not checked");
  assert.equal(rows[1].status, "Model units only");
  assert.equal(rows[2].status, "Withheld");
  assert.equal(rows[2].tone, "danger");
});

test("an unknown status is shown as unknown, never as a precise claim", () => {
  assert.equal(statusLabel("survey-grade"), "Status unknown");
  const rows = eligibilityRows({ overall: "relative", measurements: {}, reasons: [] });
  assert.ok(rows.every((r) => r.status === "Status unknown" && r.tone === ""));
});

test("the inspector width stays within its limits", () => {
  assert.equal(clampInspectorWidth(100), INSPECTOR_MIN);
  assert.equal(clampInspectorWidth(9000), INSPECTOR_MAX);
  assert.equal(clampInspectorWidth(NaN), INSPECTOR_DEFAULT);
  assert.equal(clampInspectorWidth(300.4), 300);
});

test("arrow keys widen and narrow the inspector, Home and End go to the limits", () => {
  assert.equal(widthAfterKey(288, "ArrowLeft"), 304);
  assert.equal(widthAfterKey(288, "ArrowRight"), 272);
  assert.equal(widthAfterKey(INSPECTOR_MAX, "ArrowLeft"), INSPECTOR_MAX);
  assert.equal(widthAfterKey(288, "Home"), INSPECTOR_MAX);
  assert.equal(widthAfterKey(288, "End"), INSPECTOR_MIN);
  assert.equal(widthAfterKey(288, "a"), null);
});

test("a withheld number gives the report's reason, or a plain one when there is none", () => {
  const { withheldReason } = load("eligibility.ts");
  const eligibility = { overall: "invalid", measurements: { distance: "invalid", area: "invalid", volume: "invalid" }, reasons: ["Camera heights disagree.", "Withheld for drift."] };
  assert.equal(withheldReason(eligibility, "distance"), "Camera heights disagree. Withheld for drift.");
  assert.match(withheldReason(null, "volume"), /^This project's volume numbers are not reliable enough/);
  assert.match(withheldReason(undefined, "area"), /area numbers/);
});
