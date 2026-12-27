const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const esbuild = require("esbuild");

const out = esbuild.buildSync({ entryPoints: [path.resolve(__dirname, "../src/renderer/utils/cloudLod.ts")], bundle: true, write: false, format: "cjs" });
const mod = { exports: {} };
new Function("module", "exports", out.outputFiles[0].text)(mod, mod.exports);
const { planCloud, parseNode, nodeCenter, keyOf } = mod.exports;

// Root cube 0..800 m on each side (halfsize 400), depth 0 root, two children along x at depth 1.
const h = {
  center: [400, 400, 0],
  halfsize: 400,
  nodes: [
    [0, 0, 0, 0, 1000],
    [1, 0, 0, 0, 500],
    [1, 1, 0, 0, 500],
    [2, 0, 0, 0, 200],
  ],
};

test("a far eye needs only the root", () => {
  const plan = planCloud(h, [400, 400, 100000], new Set([keyOf(0, 0, 0, 0)]));
  assert.deepEqual(plan.show, [keyOf(0, 0, 0, 0)]);
  assert.deepEqual(plan.want, []);
});

test("a near eye refines into the children it is close to", () => {
  const eye = nodeCenter(h, 1, 0, 0, 0);
  const plan = planCloud(h, [eye[0], eye[1], eye[2] + 50], new Set([keyOf(0, 0, 0, 0)]));
  assert.ok(plan.want.includes(keyOf(1, 0, 0, 0)), "child nearest the eye is wanted");
  assert.deepEqual(plan.show, [keyOf(0, 0, 0, 0)], "root stands in while its child loads");
  assert.equal(plan.want[0], keyOf(1, 0, 0, 0), "nearest first");
});

test("loaded needed nodes are shown and not requested again", () => {
  const eye = nodeCenter(h, 1, 0, 0, 0);
  const loaded = new Set([keyOf(0, 0, 0, 0), keyOf(1, 0, 0, 0)]);
  const plan = planCloud(h, [eye[0], eye[1], eye[2] + 50], loaded);
  assert.ok(plan.show.includes(keyOf(1, 0, 0, 0)));
  assert.ok(!plan.want.includes(keyOf(1, 0, 0, 0)));
});

test("parseNode returns absolute positions and 0..1 colours", () => {
  const n = 2;
  const buf = new ArrayBuffer(4 + 12 * n + 6 * n);
  const dv = new DataView(buf);
  dv.setUint32(0, n, true);
  const xyz = [1.5, -2, 3, 0.25, 0.5, -0.75];
  xyz.forEach((v, i) => dv.setFloat32(4 + 4 * i, v, true));
  const rgb = [65535, 0, 32767, 0, 65535, 65535];
  rgb.forEach((v, i) => dv.setUint16(4 + 12 * n + 2 * i, v, true));
  const parsed = parseNode(buf, [100, 200, 10]);
  assert.equal(parsed.count, 2);
  assert.deepEqual(Array.from(parsed.positions), [101.5, 198, 13, 100.25, 200.5, 9.25]);
  assert.ok(Math.abs(parsed.colors[2] - 32767 / 65535) < 1e-6);
  assert.deepEqual(Array.from(parsed.colors).slice(0, 2), [1, 0]);
});
