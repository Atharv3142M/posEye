const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const Module = require("node:module");

const DESKTOP_ROOT = path.resolve(__dirname, "..");
const esbuild = require(require.resolve("esbuild", { paths: [DESKTOP_ROOT] }));
const { renderToStaticMarkup } = require(require.resolve("react-dom/server", { paths: [DESKTOP_ROOT] }));
const React = require(require.resolve("react", { paths: [DESKTOP_ROOT] }));

const ENTRY = path.join(DESKTOP_ROOT, "src/renderer/components/GcpAlignmentWarning.tsx");
const VIEWER = path.join(DESKTOP_ROOT, "src/renderer/pages/Viewer.tsx");

function loadComponent() {
  const out = esbuild.buildSync({
    entryPoints: [ENTRY], bundle: true, write: false, format: "cjs", platform: "node",
    jsx: "automatic", target: "node20", external: ["react", "react/jsx-runtime"],
    nodePaths: [path.join(DESKTOP_ROOT, "node_modules")],
  });
  const mod = { exports: {} };
  const req = Module.createRequire(path.join(DESKTOP_ROOT, "package.json"));
  new Function("exports", "require", "module", out.outputFiles[0].text)(mod.exports, req, mod);
  return mod.exports.default;
}

const Warning = loadComponent();
const render = (job) => renderToStaticMarkup(React.createElement(Warning, { job }));
const TEXT = "Do not assume GCP alignment";

test("GCP warning shows for a relative-scale job whose submitted GCPs produced no residuals", () => {
  const job = { isGeoreferenced: false, georeferencing: { metricScaleStatus: "unreferenced" },
                gcp: { status: "submitted", engineResiduals: "missing" } };
  assert.match(render(job), new RegExp(TEXT));
  assert.equal(render({ ...job, isGeoreferenced: true }).includes(TEXT), true);
});

test("GCP warning absent when residuals were found or no GCP file was submitted", () => {
  assert.equal(render({ isGeoreferenced: true, gcp: { status: "submitted", engineResiduals: "found" } }), "");
  assert.equal(render({ isGeoreferenced: false, gcp: {} }), "");
  assert.equal(render({ isGeoreferenced: false }), "");
  assert.equal(render(null), "");
});

test("Viewer renders the GCP warning once, outside the metric/relative scale branches", () => {
  const src = fs.readFileSync(VIEWER, "utf8");
  assert.equal(src.split("<GcpAlignmentWarning").length - 1, 1, "rendered exactly once");
  assert.equal(src.includes('engineResiduals === "missing"'), false, "no second inline copy");
  const at = src.indexOf("<GcpAlignmentWarning");
  const scaleBranch = src.indexOf('{isGeoreferenced && job?.georeferencing?.metricScaleStatus === "gcp_control" ? (');
  assert.ok(scaleBranch > at && src.slice(at, scaleBranch).trim().endsWith("/>"), "placed directly before the scale branches");
});
