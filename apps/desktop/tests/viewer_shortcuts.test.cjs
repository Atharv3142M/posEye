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

const { viewerShortcut } = load("shortcuts.ts");
const open = { typing: false, modifier: false, georeferenced: true };

test("I toggles the inspector, in either case", () => {
  assert.equal(viewerShortcut("i", open), "inspector");
  assert.equal(viewerShortcut("I", open), "inspector");
});

test("M switches to the map only when the project has a position on Earth", () => {
  assert.equal(viewerShortcut("m", open), "map");
  assert.equal(viewerShortcut("m", { ...open, georeferenced: false }), null);
});

test("keys are ignored while typing or with Ctrl, Alt or Meta", () => {
  assert.equal(viewerShortcut("i", { ...open, typing: true }), null);
  assert.equal(viewerShortcut("i", { ...open, modifier: true }), null);
});

test("R and the map tool keys are left to their own handlers", () => {
  assert.equal(viewerShortcut("r", open), null);
  assert.equal(viewerShortcut("Escape", open), null);
});
