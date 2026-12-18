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

// Builds a draft with two marked points through the same edit functions the UI calls.
function twoPoints() {
  let d = T.emptyDraft();
  let r = T.addPoint(d); d = r.draft; const k1 = r.key;
  r = T.addPoint(d); d = r.draft; const k2 = r.key;
  for (const [k, xyz] of [[k1, ["500100.25", "4649800.5", "101.2"]], [k2, ["500180.75", "4649850", "99.8"]]]) {
    ["x", "y", "z"].forEach((f, i) => { d = T.updatePoint(d, k, f, xyz[i]); });
  }
  d = T.placeObservation(d, k1, "image_000001.jpg", 10, 10);
  d = T.placeObservation(d, k1, "image_000002.jpg", 11, 11);
  d = T.placeObservation(d, k2, "image_000002.jpg", 20, 20);
  d = T.placeObservation(d, k2, "image_000003.jpg", 21, 21);
  return { d, k1, k2 };
}
const ownMarks = (d, k) => d.observations.filter((o) => o.pointKey === k).map((o) => o.frame).sort();

test("one observation per point per frame: placing again moves it, removing drops only that frame", () => {
  let { d, k1, k2 } = twoPoints();
  d = T.placeObservation(d, k1, "image_000001.jpg", 12, 14);
  assert.equal(d.observations.length, 4);
  assert.deepEqual(d.observations.find((o) => o.pointKey === k1 && o.frame === "image_000001.jpg"), { pointKey: k1, frame: "image_000001.jpg", px: 12, py: 14 });
  assert.deepEqual(T.framesPerPoint(d.observations), { [k1]: 2, [k2]: 2 });
  d = T.removeObservation(d, k1, "image_000002.jpg");
  assert.deepEqual(T.framesPerPoint(d.observations), { [k1]: 1, [k2]: 2 });
});

test("finding 1: renaming through a duplicate ID keeps each point's own marks, blocks export, exports final names", () => {
  let { d, k1, k2 } = twoPoints();
  assert.deepEqual(d.points.map((p) => p.id), ["GCP1", "GCP2"]);
  const selected = k1; // the UI selects by key, so the selection stays on this row whatever its ID becomes

  d = T.updatePoint(d, k1, "id", "GCP2");
  assert.deepEqual(ownMarks(d, k1), ["image_000001.jpg", "image_000002.jpg"]);
  assert.deepEqual(ownMarks(d, k2), ["image_000002.jpg", "image_000003.jpg"]);
  const blocked = T.exportBody(d);
  assert.equal(blocked.body, undefined);
  assert.match(blocked.errors.join("\n"), /Point ID 'GCP2' is used by rows 1 and 2\. Rename one/);

  d = T.updatePoint(d, k1, "id", "GCP3");
  assert.equal(d.points.find((p) => p.key === selected).id, "GCP3");
  assert.deepEqual(ownMarks(d, k1), ["image_000001.jpg", "image_000002.jpg"]);
  assert.deepEqual(ownMarks(d, k2), ["image_000002.jpg", "image_000003.jpg"]);
  const { body, errors } = T.exportBody(d);
  assert.deepEqual(errors, []);
  assert.deepEqual(body.observations.map((o) => `${o.pointId}@${o.frame}`).sort(), [
    "GCP2@image_000002.jpg", "GCP2@image_000003.jpg", "GCP3@image_000001.jpg", "GCP3@image_000002.jpg",
  ]);

  const after = T.deletePoint(d, k1);
  assert.deepEqual(after.points.map((p) => p.key), [k2]);
  assert.deepEqual(ownMarks(after, k2), ["image_000002.jpg", "image_000003.jpg"]);
  assert.equal(after.observations.length, 2);
});

test("finding 1: export IDs are trimmed, blank or spaced IDs are actionable errors, and the marks survive", () => {
  let { d, k1 } = twoPoints();
  d = T.updatePoint(d, k1, "id", "  GCP7 ");
  assert.equal(T.exportBody(d).body.points[0].id, "GCP7");
  assert.ok(T.exportBody(d).body.observations.some((o) => o.pointId === "GCP7"));
  d = T.updatePoint(d, k1, "id", "   ");
  assert.match(T.exportBody(d).errors[0], /Row 1 has no point ID/);
  d = T.updatePoint(d, k1, "id", "GCP 7");
  assert.match(T.exportBody(d).errors[0], /contains a space.*GCP_7/);
  assert.deepEqual(ownMarks(d, k1), ["image_000001.jpg", "image_000002.jpg"]);
});

test("export body keeps exact frame names and rejects non-numeric coordinates", () => {
  let d = T.emptyDraft();
  const r = T.addPoint(d); d = r.draft;
  d = T.setCrs(d, " EPSG:32633 ");
  d = T.updatePoint(d, r.key, "x", "500000.5"); d = T.updatePoint(d, r.key, "y", "4649776.25"); d = T.updatePoint(d, r.key, "z", "12");
  d = T.placeObservation(d, r.key, "DJI_0001.JPG", 1.5, 2);
  const { body, errors } = T.exportBody(d);
  assert.deepEqual(errors, []);
  assert.deepEqual(body, {
    crsHeader: "EPSG:32633",
    points: [{ id: "GCP1", x: 500000.5, y: 4649776.25, z: 12 }],
    observations: [{ pointId: "GCP1", frame: "DJI_0001.JPG", px: 1.5, py: 2 }],
  });
  assert.match(T.exportBody(T.updatePoint(d, r.key, "x", "")).errors[0], /must be numbers/);
  assert.match(T.exportBody(T.removeObservation(d, r.key, "DJI_0001.JPG")).errors[0], /at least one/);
});

// --- finding 2: exports are tied to the draft revision ---------------------------------------------

function deferredPost() {
  const calls = [];
  const post = (body) => new Promise((resolve, reject) => calls.push({ body, resolve, reject }));
  return { post, calls };
}
const okResult = (path) => ({ ok: true, errors: [], warnings: [], summary: { pointCount: 2 }, path });

test("finding 2: a response for an older draft revision is dropped, never shown or selected", async () => {
  let { d, k1 } = twoPoints();
  const { post, calls } = deferredPost();
  const s = new T.ExportSession(post);
  s.revision = d.revision;

  const first = s.export(d);
  assert.equal(await s.export(d), "busy"); // no overlapping request while one is in flight
  assert.equal(calls.length, 1);

  d = T.placeObservation(d, k1, "image_000001.jpg", 99, 99); // move an observation
  s.draftChanged(d.revision);
  calls[0].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  assert.equal(await first, "stale");
  assert.equal(s.result, null);
  assert.deepEqual(s.sel, { gcpPath: "", taggerPath: null });

  const fresh = s.export(d);
  calls[1].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  assert.equal(await fresh, "ok");
  assert.deepEqual(s.sel, { gcpPath: "/job/gcp_tagger/gcp_list.txt", taggerPath: "/job/gcp_tagger/gcp_list.txt" });
  assert.equal(s.result.ok, true);

  // Any later edit invalidates the shown result and unselects the tagger's file.
  d = T.updatePoint(d, k1, "z", "102");
  s.draftChanged(d.revision);
  assert.equal(s.result, null);
  assert.deepEqual(s.sel, { gcpPath: "", taggerPath: null });
});

test("finding 2: neither a stale nor a late response replaces an external file the operator chose", async () => {
  let { d, k1 } = twoPoints();
  const { post, calls } = deferredPost();
  const s = new T.ExportSession(post);

  const stale = s.export(d);
  d = T.placeObservation(d, k1, "image_000001.jpg", 5, 5);
  s.draftChanged(d.revision);
  s.chooseFile("C:/survey/external_gcp_list.txt");
  calls[0].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  assert.equal(await stale, "stale");
  assert.equal(s.sel.gcpPath, "C:/survey/external_gcp_list.txt");

  // Same revision, but the operator picked a file while the export ran: the export is shown, not selected.
  const late = s.export(d);
  s.chooseFile("C:/survey/other.txt");
  calls[1].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  assert.equal(await late, "ok");
  assert.deepEqual(s.sel, { gcpPath: "C:/survey/other.txt", taggerPath: null });

  // Editing the draft keeps the external file selected.
  s.draftChanged(T.setCrs(d, "EPSG:4326").revision);
  assert.equal(s.sel.gcpPath, "C:/survey/other.txt");
});

test("an external file chosen before the export starts stays selected after a successful export", async () => {
  const { d } = twoPoints();
  const { post, calls } = deferredPost();
  const s = new T.ExportSession(post);
  s.chooseFile("C:/survey/gcp_list.txt");
  const run = s.export(d);
  calls[0].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  assert.equal(await run, "ok");
  assert.equal(s.result.ok, true);
  assert.equal(s.result.path, "/job/gcp_tagger/gcp_list.txt");
  assert.deepEqual(s.sel, { gcpPath: "C:/survey/gcp_list.txt", taggerPath: null });
});

test("finding 3 (UI side): a failed re-export never leaves the earlier export selected", async () => {
  const { d } = twoPoints();
  const { post, calls } = deferredPost();
  const s = new T.ExportSession(post);
  const a = s.export(d);
  calls[0].resolve(okResult("/job/gcp_tagger/gcp_list.txt"));
  await a;
  const b = s.export(d);
  calls[1].resolve({ ok: false, errors: ["Line 2: pixel outside"], warnings: [], summary: {}, path: null });
  assert.equal(await b, "rejected");
  assert.deepEqual(s.sel, { gcpPath: "", taggerPath: null });
  assert.deepEqual(s.result.errors, ["Line 2: pixel outside"]);
});

test("draft is kept per job for the app session", () => {
  T.saveDraft("aaaaaaaaaaaa", { ...T.emptyDraft(), crsHeader: "EPSG:4326" });
  assert.equal(T.loadDraft("aaaaaaaaaaaa").crsHeader, "EPSG:4326");
  assert.equal(T.loadDraft("bbbbbbbbbbbb").crsHeader, "");
});
