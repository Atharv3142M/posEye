const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const Module = require("node:module");

const DESKTOP_ROOT = path.resolve(__dirname, "..");
const esbuild = require(require.resolve("esbuild", { paths: [DESKTOP_ROOT] }));
const { renderToStaticMarkup } = require(require.resolve("react-dom/server", { paths: [DESKTOP_ROOT] }));
const React = require(require.resolve("react", { paths: [DESKTOP_ROOT] }));

const out = esbuild.buildSync({
  entryPoints: [path.join(DESKTOP_ROOT, "src/renderer/components/CheckpointResult.tsx")], bundle: true, write: false,
  format: "cjs", platform: "node", jsx: "automatic", target: "node20", external: ["react", "react/jsx-runtime"],
});
const mod = { exports: {} };
new Function("exports", "require", "module", out.outputFiles[0].text)(mod.exports, Module.createRequire(path.join(DESKTOP_ROOT, "package.json")), mod);
const render = (job) => renderToStaticMarkup(React.createElement(mod.exports.default, { job })).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

const POINTS = [
  { id: "gcp3", framesMarked: 9, framesUsed: 9, problem: null, dx: -0.018, dy: 0.104, dz: 0.389, error2D: 0.106, error3D: 0.403, marking3D: 0.31 },
  { id: "gcp4", framesMarked: 1, framesUsed: 1, problem: "Marked in fewer than 2 frames the engine placed." },
];
const STATS = { count: 1, rmsX: 0.018, rmsY: 0.104, rmsZ: 0.389, rmsXY: 0.106, rms3D: 0.403, max3D: 0.403 };
const job = (over = {}, gcp = { pointCount: 3 }) => ({ gcp, accuracy: { checkpoints: STATS, checkpointReport: { submitted: 2, points: POINTS, warnings: [], ...over } } });

test("a project without checkpoints shows nothing", () => {
  assert.equal(render({ accuracy: null, gcp: null }), "");
  assert.equal(render({ accuracy: { residuals: {} }, gcp: { pointCount: 3 } }), "");
});

test("the errors are shown per axis with their signs, and unmeasured points are named", () => {
  const text = render(job());
  assert.match(text, /Together \(RMS\) 0\.40 m/);
  assert.match(text, /gcp3 −0\.02 \+0\.10 \+0\.39/);
  assert.match(text, /gcp4 Marked in fewer than 2 frames/);
  assert.match(text, /1 of 2 could not be measured/);
  assert.match(text, /1 checkpoint this is an indication/);
  assert.doesNotMatch(text, /drone’s GPS placed/);
});

test("a model placed by GPS alone warns about the height system", () => {
  assert.match(render(job({}, { pointCount: 0 })), /height error includes any difference/);
});

test("a check that failed says why and shows no numbers", () => {
  const text = render({ gcp: null, accuracy: { checkpoints: null, checkpointReport: { submitted: 2, points: [], warnings: [], problem: "The engine’s result has no cameras." } } });
  assert.match(text, /has no cameras/);
  assert.doesNotMatch(text, /RMS|indication/);
});
