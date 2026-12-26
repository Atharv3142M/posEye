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

const { describeEngine } = load("engine.ts");
const { preflight } = load("preflight.ts");
const { jobState, stoppedAt, STAGES } = load("stages.ts");

test("every setup phase the main process can report has its own wording and outcome", () => {
  const fs = require("node:fs");
  const electron = ["main.cjs", "docker_startup.cjs", "nodeodm_plan.cjs"]
    .map((f) => fs.readFileSync(path.resolve(__dirname, "../electron", f), "utf8")).join("\n");
  const phases = new Set([...electron.matchAll(/(?:updateStatus\(|phase: |[?:] \[(?="[a-z_]+", "[A-Z]))"([a-z_]+)"/g)].map((m) => m[1]));
  for (const generic of ["api", "api_ready", "setup_checking", "starting", "ready"]) phases.delete(generic);
  assert.ok(phases.size >= 10, `found only ${[...phases]}`);
  for (const phase of phases) assert.notEqual(describeEngine(phase, null).title, "Starting posEye", phase);
});

test("an engine that stops after setup is not shown as ready", () => {
  assert.equal(describeEngine("ready", true).state, "ready");
  assert.equal(describeEngine("ready", null).state, "working");
  assert.equal(describeEngine("ready", false).state, "failed");
  assert.equal(describeEngine("nodeodm_pulling", false).state, "working", "not answering is expected while downloading");
});

const READY = { state: "ready", title: "Engine ready" };
const base = { video: { durationS: 12, fps: 30, width: 1280, height: 720 }, videoError: null, fps: 3, telemetry: null, telemetryError: null, hasSrt: false, freeGb: 100, engine: READY };
const blocked = (input) => preflight({ ...base, ...input }).some((c) => c.tone === "danger");
const labels = (input) => preflight({ ...base, ...input }).map((c) => c.label).join("|");

test("preflight blocks what cannot succeed and only warns about relative scale", () => {
  assert.equal(blocked({}), false);
  assert.match(labels({}), /Up to 36 frames\|No telemetry/);
  assert.equal(blocked({ videoError: "unreadable" }), true);
  assert.equal(blocked({ freeGb: 2 }), true);
  assert.equal(blocked({ engine: { state: "working", title: "Starting Docker" } }), true);
  assert.equal(blocked({ hasSrt: true, telemetryError: "gone" }), true);
  assert.equal(blocked({ hasSrt: true, telemetry: { entries: 9, positions: 0 } }), false);
  assert.match(labels({ hasSrt: true, telemetry: { entries: 9, positions: 0 } }), /no GPS positions/);
  assert.match(labels({ hasSrt: true, telemetry: { entries: 9, positions: 8 } }), /8 GPS positions/);
});

test("preflight says what older telemetry cannot give", () => {
  const good = { entries: 12, positions: 12, firstPositionS: 0, lastPositionS: 12, altitudeReferences: { absolute: 12 }, positionDecimals: 6 };
  const found = (change) => labels({ hasSrt: true, telemetry: { ...good, ...change } });
  assert.doesNotMatch(found({}), /differ|elevations|Coarse/);
  assert.match(found({ altitudeReferences: { relative: 12 } }), /No real elevations/);
  assert.match(found({ positionDecimals: 4 }), /Coarse positions/);
  assert.match(found({ lastPositionS: 60 }), /lengths differ/);
  assert.match(found({ firstPositionS: 8 }), /lengths differ/);
  assert.doesNotMatch(found({ firstPositionS: 1, lastPositionS: 11 }), /differ/, "older drones start one second in");
  assert.equal(blocked({ hasSrt: true, telemetry: { ...good, positionDecimals: 4, lastPositionS: 60 } }), false);
});

test("a stopped job is marked at the stage it reached, and never shows a raw stage id", () => {
  const order = STAGES.map((s) => s.id);
  assert.equal(stoppedAt(order, [{ stage: "queued" }, { stage: "extracting" }, { stage: "error" }]), order.indexOf("extracting"));
  assert.equal(stoppedAt(order, []), -1);
  for (const id of [...order, "error", "cancelled", "interrupted"]) assert.doesNotMatch(jobState(id).label, /_/);
});

test("Fit keeps every corner in view and fills the canvas for long, tall and tiny models", () => {
  const THREE = require("three");
  const { fitDistance, FIT_DIRECTION } = load("framing.ts");
  for (const [x, y, z] of [[992, 37, 495], [20, 300, 20], [0.4, 0.2, 0.3], [30, 5, 900]]) for (const aspect of [0.8, 1.7]) {
    const camera = new THREE.PerspectiveCamera(50, aspect, 0.001, 1e6);
    camera.position.copy(FIT_DIRECTION).multiplyScalar(fitDistance(new THREE.Vector3(x, y, z), 50, aspect));
    camera.lookAt(0, 0, 0); camera.updateMatrixWorld();
    let edge = 0;
    for (const a of [-x, x]) for (const b of [-y, y]) for (const c of [-z, z]) {
      const p = new THREE.Vector3(a / 2, b / 2, c / 2).project(camera);
      edge = Math.max(edge, Math.abs(p.x), Math.abs(p.y));
    }
    if (x > 1) assert.ok(edge <= 1 && edge > 0.85, `${[x, y, z]} at ${aspect}: ${edge}`);
    else assert.ok(edge <= 1, `tiny model at ${aspect}: ${edge}`);
  }
});

const { comparisonRows, comparisonSummary } = load("comparison.ts");

test("a repeated run says what is the same, what differs and what was never recorded", () => {
  const same = { inputs: true, settings: true, software: true, engine: true, frames: true, outputs: false };
  assert.deepEqual(comparisonRows(same).map((r) => r.value), ["Same", "Same", "Same", "Same", "Same", "Different"]);
  assert.match(comparisonSummary(same), /engine/i, "different files from equal inputs come from the engine");
  assert.match(comparisonSummary({ ...same, outputs: true }), /same files/i);
  assert.doesNotMatch(comparisonSummary({ ...same, frames: false }), /engine/i);
  assert.match(comparisonSummary({ ...same, frames: false, software: false }), /software/i);
  assert.equal(comparisonRows({ ...same, inputs: null })[0].value, "Not recorded");
  assert.match(comparisonSummary({ ...same, inputs: null }), /cannot be confirmed/i);
});
