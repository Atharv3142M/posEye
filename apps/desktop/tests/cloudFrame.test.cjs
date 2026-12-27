const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");
const { Object3D, Vector3 } = require("three");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/cloudFrame.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { placeCloudObject, clipPlanes, inClipBand } = mod.exports;

// convert.py bakes the GLB with (x, y, z) -> (x, z, -y), after subtracting the model origin.
const bake = ([x, y, z]) => [x, z, -y];
const origin = [171.8, 86.1, 123.9];
const modelPts = [
  [10, 20, 30],
  [-50, 80, 245],
  [300, -40, -61],
];
const meshVerts = modelPts.map((p) => bake(p.map((v, i) => v - origin[i])));
const center = [0, 1, 2].map((i) => {
  const vals = meshVerts.map((v) => v[i]);
  return (Math.min(...vals) + Math.max(...vals)) / 2;
});

// The scene position of a mesh vertex: the GLB is only offset by -centre.
const meshScene = (v) => new Vector3(v[0] - center[0], v[1] - center[1], v[2] - center[2]);

// A point as the viewer holds it: model point minus origin, in the cloud object's local frame.
function cloudScene(zUp, p) {
  const obj = new Object3D();
  placeCloudObject(obj, new Vector3(...center), zUp);
  obj.updateMatrixWorld(true);
  return new Vector3(...p.map((v, i) => v - origin[i])).applyMatrix4(obj.matrixWorld);
}

test("cloud points land on the same scene position as the mesh vertex at that model point", () => {
  modelPts.forEach((p, i) => {
    const m = meshScene(meshVerts[i]);
    const c = cloudScene(true, p);
    assert.ok(c.distanceTo(m) < 1e-9, `point ${i}: cloud ${c.toArray()} vs mesh ${m.toArray()}`);
  });
});

test("without the Z-up rotation the cloud would stand on edge", () => {
  const m = meshScene(meshVerts[1]);
  const c = cloudScene(false, modelPts[1]);
  assert.ok(c.distanceTo(m) > 1, "expected a visible offset when the rotation is missing");
});

test("a height band keeps only the heights between its limits, measured up from the base", () => {
  // base -100, low 10, high 50: the band is scene Y from -90 to -50
  const planes = clipPlanes({ low: 10, high: 50 }, -100);
  const kept = (y) => planes.every((pl) => pl.distanceToPoint(new Vector3(0, y, 0)) >= 0);
  assert.equal(kept(-95), false, "below the band");
  assert.equal(kept(-90), true, "at the low limit");
  assert.equal(kept(-70), true, "inside the band");
  assert.equal(kept(-50), true, "at the high limit");
  assert.equal(kept(-45), false, "above the band");
  assert.deepEqual(clipPlanes(null, 0), []);
});

test("picks check the same band: a height inside it is kept, outside it is skipped", () => {
  const band = { low: 10, high: 50 };
  assert.equal(inClipBand(band, -100, -95), false);
  assert.equal(inClipBand(band, -100, -90), true);
  assert.equal(inClipBand(band, -100, -50), true);
  assert.equal(inClipBand(band, -100, -45), false);
  assert.equal(inClipBand(null, -100, 999), true);
});
