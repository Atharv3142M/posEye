const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const Module = require("node:module");

const DESKTOP_ROOT = path.resolve(__dirname, "..");
const esbuild = require(require.resolve("esbuild", { paths: [DESKTOP_ROOT] }));

function load(rel) {
  const out = esbuild.buildSync({
    entryPoints: [path.join(DESKTOP_ROOT, rel)], bundle: true, write: false, format: "cjs", platform: "node", target: "node20",
  });
  const mod = { exports: {} };
  new Function("exports", "require", "module", out.outputFiles[0].text)(mod.exports, Module.createRequire(__filename), mod);
  return mod.exports;
}

const T = load("src/renderer/utils/gcpTagger.ts");
const close = (a, b) => assert.ok(Math.abs(a - b) < 0.01, `${a} != ${b}`);

test("wide frame in a taller box is letterboxed top and bottom and maps back to original pixels", () => {
  // 3840x2160 frame shown in an 800x600 box: scale 800/3840, image 450 px tall, 75 px bars above and below.
  const f = T.containFit(3840, 2160, 800, 600);
  close(f.scale, 800 / 3840); close(f.offsetX, 0); close(f.offsetY, 75);
  assert.deepEqual(T.boxToImage(0, 75, 3840, 2160, 800, 600), { px: 0, py: 0 });
  assert.deepEqual(T.boxToImage(800, 525, 3840, 2160, 800, 600), { px: 3840, py: 2160 });
  assert.deepEqual(T.boxToImage(400, 300, 3840, 2160, 800, 600), { px: 1920, py: 1080 });
  // Clicks in the letterbox bars are ignored.
  assert.equal(T.boxToImage(400, 70, 3840, 2160, 800, 600), null);
  assert.equal(T.boxToImage(400, 530, 3840, 2160, 800, 600), null);
});

test("tall frame in a wide box is pillarboxed and the mapping round-trips through zoom", () => {
  // 1000x2000 frame in a 1200x500 box: scale 0.25, image 250 px wide centred at x 475..725.
  assert.equal(T.boxToImage(470, 250, 1000, 2000, 1200, 500), null);
  assert.deepEqual(T.boxToImage(475 + 125, 250, 1000, 2000, 1200, 500), { px: 500, py: 1000 });
  for (const zoom of [1, 2, 4]) {
    const { bx, by } = T.imageToBox(123.45, 1876.5, 1000, 2000, 1200 * zoom, 500 * zoom);
    const back = T.boxToImage(bx, by, 1000, 2000, 1200 * zoom, 500 * zoom);
    close(back.px, 123.45); close(back.py, 1876.5);
  }
});

test("one observation per point per frame: placing again moves it, removing drops only that frame", () => {
  let obs = [];
  obs = T.placeObservation(obs, "A", "image_000001.jpg", 10, 10);
  obs = T.placeObservation(obs, "A", "image_000001.jpg", 12, 14);
  obs = T.placeObservation(obs, "A", "image_000002.jpg", 5, 5);
  obs = T.placeObservation(obs, "B", "image_000001.jpg", 1, 1);
  assert.equal(obs.length, 3);
  assert.deepEqual(obs.find((o) => o.pointId === "A" && o.frame === "image_000001.jpg"), { pointId: "A", frame: "image_000001.jpg", px: 12, py: 14 });
  assert.deepEqual(T.framesPerPoint(obs), { A: 2, B: 1 });
  obs = T.removeObservation(obs, "A", "image_000002.jpg");
  assert.deepEqual(T.framesPerPoint(obs), { A: 1, B: 1 });
});

test("export body keeps exact frame names and rejects non-numeric coordinates", () => {
  const draft = {
    crsHeader: " EPSG:32633 ",
    points: [{ id: "GCP1", x: "500000.5", y: "4649776.25", z: "12" }],
    observations: [{ pointId: "GCP1", frame: "DJI_0001.JPG", px: 1.5, py: 2 }, { pointId: "gone", frame: "x.jpg", px: 0, py: 0 }],
  };
  const { body, errors } = T.exportBody(draft);
  assert.deepEqual(errors, []);
  assert.deepEqual(body, {
    crsHeader: "EPSG:32633",
    points: [{ id: "GCP1", x: 500000.5, y: 4649776.25, z: 12 }],
    observations: [{ pointId: "GCP1", frame: "DJI_0001.JPG", px: 1.5, py: 2 }],
  });
  assert.match(T.exportBody({ ...draft, points: [{ id: "GCP1", x: "", y: "1", z: "1" }] }).errors[0], /must be numbers/);
  assert.match(T.exportBody({ ...draft, observations: [] }).errors[0], /at least one/);
});

test("draft is kept per job for the app session", () => {
  T.saveDraft("aaaaaaaaaaaa", { crsHeader: "EPSG:4326", points: [], observations: [] });
  assert.equal(T.loadDraft("aaaaaaaaaaaa").crsHeader, "EPSG:4326");
  assert.equal(T.loadDraft("bbbbbbbbbbbb").crsHeader, "");
});
