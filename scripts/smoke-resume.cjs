// Checks the queue and resuming in a running app, with a stand-in for the engine: CI's Windows machines cannot run Linux
// containers. It proves that the app's own service, bundled FFmpeg and Resume button work, not that a real model comes out.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const { differingShare } = require("./viewer-pixels.cjs");
const http = require("node:http");
const path = require("node:path");
const zlib = require("node:zlib");

/** A ZIP file without compression. */
function zip(files) {
  const parts = [], index = [];
  let offset = 0;
  for (const [name, text] of Object.entries(files)) {
    const data = Buffer.from(text), id = Buffer.from(name);
    const fields = Buffer.alloc(26); // from "version needed" to "extra length", the same in both headers
    fields.writeUInt16LE(20, 0);
    fields.writeUInt16LE(0x21, 8); // 1 January 1980
    fields.writeUInt32LE(zlib.crc32(data), 10);
    fields.writeUInt32LE(data.length, 14);
    fields.writeUInt32LE(data.length, 18);
    fields.writeUInt16LE(id.length, 22);
    const at = Buffer.alloc(14);
    at.writeUInt32LE(offset, 10);
    parts.push(Buffer.from("PK\x03\x04"), fields, id, data);
    index.push(Buffer.from("PK\x01\x02\x14\x00"), fields, at, id);
    offset += 30 + id.length + data.length;
  }
  const directory = Buffer.concat(index), end = Buffer.alloc(22);
  end.write("PK\x05\x06");
  end.writeUInt16LE(Object.keys(files).length, 8);
  end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...parts, directory, end]);
}

/** 64 x 64 pixels of 0.1 m in EPSG:32632: an orange orthophoto, or heights of `level` metres with an empty top row. */
function geoTiff(level) {
  const size = 64, heights = level !== undefined;
  const pixels = heights
    ? Buffer.from(new Float32Array(size * size).fill(level).fill(-9999, 0, size).buffer)
    : Buffer.alloc(size * size * 3, Buffer.from([245, 106, 29]));
  const doubles = (...v) => Buffer.from(new Float64Array(v).buffer), shorts = (...v) => Buffer.from(new Uint16Array(v).buffer);
  const tags = [ // tag, type (3 = 16 bit, 4 = 32 bit, 12 = double), count, value or data
    [256, 4, 1, size], [257, 4, 1, size], heights ? [258, 3, 1, 32] : [258, 3, 3, shorts(8, 8, 8)], [259, 3, 1, 1], [262, 3, 1, heights ? 1 : 2], [273, 4, 1, 8],
    [277, 3, 1, heights ? 1 : 3], [278, 4, 1, size], [279, 4, 1, pixels.length], ...(heights ? [[339, 3, 1, 3]] : []),
    [33550, 12, 3, doubles(0.1, 0.1, 0)], [33922, 12, 6, doubles(0, 0, 0, 649185, 5318240, 0)],
    [34735, 3, 16, shorts(1, 1, 0, 3, 1024, 0, 1, 1, 1025, 0, 1, 1, 3072, 0, 1, 32632)], ...(heights ? [[42113, 2, 6, Buffer.from("-9999\0")]] : []),
  ];
  const at = 8 + pixels.length, index = Buffer.alloc(2 + tags.length * 12 + 4), extra = [];
  let next = at + index.length;
  index.writeUInt16LE(tags.length, 0);
  tags.forEach(([tag, type, count, value], i) => {
    const o = 2 + i * 12;
    index.writeUInt16LE(tag, o);
    index.writeUInt16LE(type, o + 2);
    index.writeUInt32LE(count, o + 4);
    index.writeUInt32LE(typeof value === "number" ? value : next, o + 8);
    if (typeof value !== "number") { extra.push(value); next += value.length; }
  });
  const head = Buffer.from("II*\0\0\0\0\0", "latin1");
  head.writeUInt32LE(at, 4);
  return Buffer.concat([head, pixels, index, ...extra]);
}

// Cameras 40 m above the ground at 500 m, looking straight down with north up, 0.5 m apart from west to east.
const WIDTH = 640, HEIGHT = 480, CAMERAS = Array.from({ length: 60 }, (_, i) => ({ name: `image_${String(i + 1).padStart(6, "0")}.jpg`, x: 649180 + i * 0.5, y: 5318237, z: 540 }));
/** The pixel where a camera sees a place. */
const seen = (camera, [x, y, z]) => [x - camera.x, camera.y - y].map((d, i) => (d / (camera.z - z)) * WIDTH + [WIDTH, HEIGHT][i] / 2 - 0.5);

/** What the engine returns for the frames it got. */
const result = (sent) => zip({
  "odm_orthophoto/odm_orthophoto.tif": geoTiff(),
  "odm_dem/dsm.tif": geoTiff(512.5),
  "odm_texturing/odm_textured_model_geo.obj": "v 0 0 0\nv 9 0 0\nv 9 9 1\nv 0 9 0\nf 1 2 3\nf 1 3 4\n",
  "odm_georeferencing/coords.txt": "WGS84 UTM 32N\n649185 5318233\n",
  "odm_georeferencing/proj.txt": "+proj=utm +zone=32 +datum=WGS84 +units=m +no_defs",
  "cameras.json": JSON.stringify({ "stand-in": { projection_type: "perspective", width: WIDTH, height: HEIGHT, focal: 1, k1: 0, k2: 0 } }),
  "odm_report/shots.geojson": JSON.stringify({ type: "FeatureCollection", features: CAMERAS.filter((c) => sent.includes(c.name)).map((c) => ({
    type: "Feature", properties: { filename: c.name, camera: "v2 stand-in", width: WIDTH, height: HEIGHT, translation: [c.x, c.y, c.z], rotation: [Math.PI, 0, 0] },
    geometry: null,
  })) }),
});

/** Speaks as much of NodeODM 3.6.2 as posEye uses. Tasks run until finish() is called. */
async function startEngine(port = 3000) {
  const tasks = new Map();
  let done = false;
  const server = http.createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = Buffer.concat(chunks).toString("latin1");
    const json = (value) => { res.setHeader("Content-Type", "application/json"); res.end(JSON.stringify(value)); };
    const [, , a, b, c] = req.url.split("?")[0].split("/");
    if (req.url === "/info") return json({ version: "3.6.2", engine: "stand-in", engineVersion: "none", taskQueueCount: 0 });
    if (b === "init") {
      const uuid = `task-${tasks.size + 1}`;
      tasks.set(uuid, { images: 0, cancelled: false, sent: "" });
      return json({ uuid });
    }
    if (b === "upload") { tasks.get(c).images += body.split('name="images"').length - 1; tasks.get(c).sent += body.match(/filename="[^"]*"/g)?.join(" "); return json({ success: true }); }
    if (b === "commit") return json({ uuid: c });
    if (a === "cancel") {
      const task = tasks.get(/task-\d+/.exec(body)?.[0]);
      if (task) task.cancelled = true;
      return json({ success: true });
    }
    const task = tasks.get(a);
    if (!task) return json({ error: `${a} not found` });
    if (b === "info") return json({ uuid: a, status: { code: task.cancelled ? 50 : done ? 40 : 20 }, progress: done ? 100 : 40, options: [] });
    if (b === "output") return json([]);
    if (b === "download") return res.end(result(task.sent));
    res.statusCode = 404;
    res.end();
  });
  await new Promise((ok, fail) => server.once("error", fail).listen(port, "127.0.0.1", ok));
  return { tasks, finish: () => { done = true; }, close: () => { server.closeAllConnections(); server.close(); } };
}

/** launch() starts the app and returns { evaluate(expression), kill() }; kill() ends the app and its service at once. */
async function checkResume({ launch, ffmpeg, folder, until, enginePort = 3000, shotPath }) {
  fs.mkdirSync(folder, { recursive: true });
  const video = path.join(folder, "flight.mp4"), srt = path.join(folder, "flight.srt");
  // A committed 6 s clip: the shipped minimal FFmpeg has no test-source or crop filter, so it cannot make one.
  fs.copyFileSync(path.join(__dirname, "fixtures", "smoke-flight.mp4"), video);
  fs.writeFileSync(srt, Array.from({ length: 6 }, (_, i) =>
    `${i + 1}\n00:00:0${i},000 --> 00:00:0${i + 1},000\n[latitude: 48.00${i}000] [longitude: 11.000000] [rel_alt: 40.0 abs_alt: 500.0]\n`).join("\n"));

  const engine = await startEngine(enginePort);
  let app;
  const api = (method, route, body) => app.evaluate(`(async () => {
    const { apiBase, apiToken } = await window.dt.env();
    const r = await fetch(apiBase + ${JSON.stringify(route)}, { method: ${JSON.stringify(method)}, body: ${JSON.stringify(body && JSON.stringify(body))},
      headers: { Authorization: "Bearer " + apiToken, "Content-Type": "application/json" } });
    if (!r.ok) throw new Error(r.status + " " + await r.text());
    return r.json();
  })()`);
  // The app's file picker and drop handler grant chosen files to the engine. The smoke's files are chosen the same way here.
  const grant = (paths) => app.evaluate(`window.dt.grantImports(${JSON.stringify(paths)}).then((r) => { if (!r.ok) throw new Error("grant refused: " + r.error); return r; })`);
  const job = (id) => api("GET", `/jobs/${id}`);
  const reached = (id, stage) => until(`project at "${stage}"`, 60000, async () => {
    const now = await job(id);
    if (now.stage === "error") throw new Error(now.error);
    return now.stage === stage && now;
  });
  const ready = () => until("engine accepted", 60000, () => app.evaluate("window.dt.getStatus().then((s) => s.phase === 'ready')"));
  const pressResume = async (id) => {
    await app.evaluate(`location.hash = "#/processing/${id}"`);
    await until("Resume button", 20000, () => app.evaluate(
      `(() => { const b = [...document.querySelectorAll("button")].find((x) => x.innerText === "Resume"); b?.click(); return Boolean(b); })()`));
    await until("project resumed", 20000, async () => !(await job(id)).resumeFrom);
  };

  try {
    app = await launch();
    await ready();
    await grant([video, srt]);
    const a = await api("POST", "/jobs", { videoPath: video, srtPath: srt, preset: "low", name: "first" });
    const b = await api("POST", "/jobs", { videoPath: video, srtPath: srt, preset: "low", name: "second" });
    await reached(a.id, "reconstructing");
    assert.match((await job(b.id)).message, /Waiting for 1 other project/);
    assert.equal(engine.tasks.size, 1, "one project at a time");
    await app.kill();
    console.log("stopped while one project was in the engine and one was waiting");

    app = await launch();
    await ready();
    await grant([video, srt]);
    assert.deepEqual([(await job(a.id)).resumeFrom, (await job(b.id)).resumeFrom], ["engine", "queue"]);
    await pressResume(a.id);
    await reached(a.id, "reconstructing");
    await pressResume(b.id);
    engine.finish();
    const done = [await reached(a.id, "ready"), await reached(b.id, "ready")];
    assert.ok(done.every((j) => j.isGeoreferenced && j.hasModel && j.geotagged === j.frameCount && j.frameCount >= 8), JSON.stringify(done));
    assert.deepEqual([...engine.tasks.values()].map((t) => [t.images, t.cancelled]), done.map((j) => [j.frameCount, false]), "each project was sent once");
    // GDAL and PROJ need their own data files, which only the packaged service can prove it has.
    await app.evaluate(`location.hash = "#/viewer/${a.id}"`);
    await until("Map button", 20000, () => app.evaluate(
      `(() => { const b = [...document.querySelectorAll("button")].find((x) => x.innerText === "Map" && !x.disabled); b?.click(); return Boolean(b); })()`));
    try {
      await until("orthophoto on the map", 30000, () => app.evaluate(`[...document.querySelectorAll(".leaflet-tile-loaded")].some((t) => t.naturalWidth === 256)`));
    } catch (err) {
      // Diagnostics for a timeout: the map's size, every tile's state and what the page reports about itself.
      const state = await app.evaluate(`(() => {
        const box = (sel) => { const el = document.querySelector(sel); if (!el) return null; const r = el.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; };
        return {
          map: box(".map"), viewport: box(".map-column .viewport"), column: box(".map-column"), replay: box(".flight-replay"),
          tiles: [...document.querySelectorAll(".leaflet-tile")].map((t) => [t.complete, t.naturalWidth, t.className]).slice(0, 8),
          tileCount: document.querySelectorAll(".leaflet-tile").length,
          picture: [...document.querySelectorAll(".map, .map-column")].length,
          hash: location.hash, text: (document.querySelector(".viewer-body")?.innerText ?? "").slice(0, 300),
        };
      })()`).catch((e) => ({ evaluateFailed: e.message }));
      throw new Error(`${err.message}; map state ${JSON.stringify(state)}`);
    }
    const map = await api("GET", `/jobs/${a.id}/map`);
    assert.equal(map.crs.epsg, 32632);
    assert.equal(map.track.length, 1);
    assert.ok(map.frames.length >= 8 && map.frames.every((f) => f.gps && f.timeS != null), JSON.stringify(map.frames[0]));
    assert.ok(Math.hypot(map.track[0][0][0] - 649187.87, map.track[0][0][1] - 5318235.61) < 0.01, `48 N 11 E became ${map.track[0][0]}`);
    console.log("the map shows the orthophoto, the flight path and every frame");
    const place = await api("GET", `/jobs/${a.id}/map/heights?x=649187.05&y=5318237.05`);
    assert.deepEqual(place, { dsm: { height: 512.5, slopeDeg: 0 }, dtm: null });
    assert.equal((await api("GET", `/jobs/${a.id}/map/heights?x=649187.05&y=5318239.95`)).dsm.height, null, "an empty cell has no height");
    assert.ok(await app.evaluate(
      `(() => { const l = [...document.querySelectorAll(".inspector label")].find((x) => x.innerText.startsWith("Surface heights")); l?.click(); return Boolean(l); })()`));
    await until("heights on the map", 30000, () => app.evaluate(
      `[...document.querySelectorAll(".leaflet-tile-loaded")].some((t) => t.src.includes("/map/heights/dsm") && t.naturalWidth === 256) && Boolean(document.querySelector(".legend"))`));
    // The stand-in's cameras do not agree with their GPS altitude, so the project withholds every metric value.
    const refusedLine = await api("POST", `/jobs/${a.id}/map/measure`, { type: "line", points: [[649186.05, 5318237.05], [649188.05, 5318237.05]] }).then(() => "", (e) => String(e));
    assert.match(refusedLine, /409.*withheld/, `a distance the project cannot back up must be withheld, got: ${refusedLine}`);
    console.log("the map shows the heights, and none where the file is empty");
    const press = (label) => app.evaluate(
      `(() => { const b = [...document.querySelectorAll("button")].find((x) => x.innerText === ${JSON.stringify(label)} && !x.disabled); b?.click(); return Boolean(b); })()`);
    assert.ok(await press("Area"), "an area can be drawn");
    const click = (x, y) => app.evaluate(`(() => { const m = document.querySelector(".map"), r = m.getBoundingClientRect();
      for (const type of ["mousedown", "mouseup", "click"]) m.dispatchEvent(new MouseEvent(type, { bubbles: true, detail: 1, clientX: r.left + r.width / 2 + ${x}, clientY: r.top + r.height / 2 + ${y} })); })()`);
    for (const [x, y] of [[-40, -40], [40, -40], [40, 40], [-40, 40]]) await click(x, y);
    await until("the area kept with the project", 20000, async () => (await press("Done"), (await api("GET", `/jobs/${a.id}/map/annotations`)).length === 1));
    const [area] = await api("GET", `/jobs/${a.id}/map/annotations`);
    assert.ok(area.points.length === 4 && area.withheld?.includes("area") && Object.keys(area.measured).length === 0, JSON.stringify(area));
    const refusedArea = await api("POST", `/jobs/${a.id}/map/measure`, { type: "area", points: [[649186, 5318235], [649190, 5318235], [649190, 5318238], [649186, 5318238]] }).then(() => "", (e) => String(e));
    assert.match(refusedArea, /409.*withheld/, `an area the project cannot back up must be withheld, got: ${refusedArea}`);
    await until("the area in the list", 20000, () => app.evaluate(`document.querySelector(".drawings")?.innerText.includes("Area 1")`));
    const head = await app.evaluate(`(async () => { const { apiBase, apiToken } = await window.dt.env();
      const r = await fetch(apiBase + "/jobs/${a.id}/assets/measurements.gpkg", { headers: { Authorization: "Bearer " + apiToken } }); return (await r.text()).slice(0, 15); })()`);
    assert.equal(head, "SQLite format 3", "the packaged service can write a GeoPackage");
    console.log("an area drawn on the map was kept without its numbers, which this project withholds, and exported");
    assert.ok(await press("Next"), "a frame can be selected on the map");
    assert.ok(await press("3D"));
    await until("the selected frame beside the 3D model", 60000, () => app.evaluate(
      `!document.querySelector(".map") && document.querySelector(".inspector")?.innerText.includes(${JSON.stringify(map.frames[0].name)})`));
    console.log("the frame selected on the map is selected in the 3D view");

    const c = await api("POST", "/jobs", { videoPath: video, srtPath: srt, preset: "low", name: "checked", pauseForGcp: true });
    await reached(c.id, "awaiting_gcp");
    // Each point is surveyed 0.1 m east, 0.2 m south and 0.3 m below where the cameras see it.
    const targets = [[649182, 5318239, 500], [649185, 5318234, 501]];
    const { frames } = await api("GET", `/jobs/${c.id}/frames`), marked = CAMERAS.slice(0, 6);
    assert.ok(marked.every((m) => frames.some((f) => f.name === m.name && f.width === WIDTH && f.height === HEIGHT)), JSON.stringify(frames));
    const exported = await api("POST", `/jobs/${c.id}/gcp/export`, {
      crsHeader: "EPSG:32632",
      points: targets.map(([x, y, z], i) => ({ id: `CHECK${i + 1}`, x: x + 0.1, y: y - 0.2, z: z - 0.3, role: "checkpoint" })),
      observations: targets.flatMap((t, i) => marked.map((m) => { const [px, py] = seen(m, t); return { pointId: `CHECK${i + 1}`, frame: m.name, px, py }; })),
    });
    assert.ok(exported.ok && exported.path === null && exported.checkPath, JSON.stringify(exported));
    await app.evaluate(`location.hash = "#/processing/${c.id}"`);
    await grant([exported.checkPath]);
    await api("POST", `/jobs/${c.id}/gcp`, { gcpPath: "", checkPath: exported.checkPath });
    const checked = await reached(c.id, "ready");
    const sent = [...engine.tasks.values()].at(-1);
    assert.equal(sent.images, checked.frameCount, "only the frames were sent");
    assert.doesNotMatch(sent.sent, /\.txt/, "the engine did not get the checkpoints");
    for (const p of checked.accuracy.checkpointReport.points) {
      assert.ok([p.dx + 0.1, p.dy - 0.2, p.dz - 0.3].every((d) => Math.abs(d) < 0.005), JSON.stringify(p));
    }
    assert.equal(checked.accuracy.checkpoints.count, 2);
    await until("the model opened by itself", 20000, () => app.evaluate(`location.hash === "#/viewer/${c.id}"`));
    await until("the error at the checkpoints beside the model", 60000, () => app.evaluate(
      `/Error at checkpoints[\\s\\S]*0\\.37 m[\\s\\S]*CHECK2/.test(document.querySelector(".inspector")?.innerText)`));
    // The 3D view must draw: a WebGL context exists, the page shows no "could not be shown" error, and a model is on screen.
    await until("the 3D view draws the model", 30000, () => app.evaluate(`(() => {
      if (document.body.innerText.includes("could not be shown")) throw new Error("the 3D view says it could not be shown");
      const canvas = document.querySelector("canvas");
      return Boolean(canvas && canvas.width > 0 && (canvas.getContext("webgl2") || canvas.getContext("webgl")));
    })()`));
    console.log("the 3D view has a WebGL context and draws the stand-in model");
    if (shotPath && app.capture) {
      // A blank canvas is one colour. Require the viewer area to differ from its most common colour, and print the share.
      const rect = JSON.parse(await app.evaluate(`JSON.stringify((() => { const r = document.querySelector("canvas").getBoundingClientRect();
        return { x: r.x, y: r.y, w: r.width, h: r.height, scale: window.devicePixelRatio }; })())`));
      await app.capture(shotPath);
      const { share, colours, width, height } = differingShare(shotPath, rect, rect.scale);
      console.log(`saved ${shotPath}; the 3D view area is ${width}x${height} px with ${colours} colours, ${(share * 100).toFixed(2)}% differing from its most common colour`);
      assert.ok(share >= 0.01, `the 3D view is blank: only ${(share * 100).toFixed(2)}% of its area differs from its background`);
    }
    await api("DELETE", `/jobs/${c.id}`);
    console.log("two checkpoints were kept from the engine and their known error was measured");

    // A project with no flight log has no GPS to disagree with its cameras, so its measurements are not withheld.
    const d = await api("POST", "/jobs", { videoPath: video, preset: "low", name: "valid", pauseForGcp: true });
    await reached(d.id, "awaiting_gcp");
    const dMarked = CAMERAS.slice(0, 6), dTargets = [[649182, 5318239, 500], [649185, 5318234, 501]];
    const dExport = await api("POST", `/jobs/${d.id}/gcp/export`, {
      crsHeader: "EPSG:32632",
      // Without a flight log the engine needs control points to place the model at all.
      points: [...dTargets.map(([x, y, z], i) => ({ id: `GCP${i + 1}`, x, y, z, role: "control" })),
        ...dTargets.map(([x, y, z], i) => ({ id: `CHECK${i + 1}`, x: x + 0.1, y: y - 0.2, z: z - 0.3, role: "checkpoint" }))],
      observations: [...dTargets.map((t, i) => ({ id: `GCP${i + 1}`, t })), ...dTargets.map((t, i) => ({ id: `CHECK${i + 1}`, t }))].flatMap(({ id, t }) =>
        dMarked.map((m) => { const [px, py] = seen(m, t); return { pointId: id, frame: m.name, px, py }; })),
    });
    assert.ok(dExport.ok && dExport.path && dExport.checkPath, JSON.stringify(dExport));
    await app.evaluate(`location.hash = "#/processing/${d.id}"`);
    await grant([dExport.path, dExport.checkPath]);
    await api("POST", `/jobs/${d.id}/gcp`, { gcpPath: dExport.path, checkPath: dExport.checkPath });
    await reached(d.id, "ready");
    const dQuality = await api("GET", `/jobs/${d.id}/quality`);
    assert.notEqual(dQuality.measurementEligibility.measurements.distance, "invalid", JSON.stringify(dQuality.measurementEligibility));
    const dLine = await api("POST", `/jobs/${d.id}/map/measure`, { type: "line", points: [[649186.05, 5318237.05], [649188.05, 5318237.05]] });
    assert.ok(dLine.profile.dsm.length === 21 && dLine.profile.dsm.every((z) => z === 512.5), JSON.stringify(dLine.profile));
    const dArea = await api("POST", `/jobs/${d.id}/map/measure`, { type: "area", points: [[649186, 5318235], [649190, 5318235], [649190, 5318238], [649186, 5318238]] });
    assert.ok(dArea.measured.areaM2 === 12 && Math.abs(dArea.measured.dsm.areaM2 - 12) < 1e-9, JSON.stringify(dArea.measured));
    await api("DELETE", `/jobs/${d.id}`);
    console.log("a project whose measurements are valid measures lines and areas, and they are shown");

    for (const [j, from] of [[a, "engine"], [b, "queue"]]) {
      const record = await api("GET", `/jobs/${j.id}/assets/manifest.json`);
      assert.deepEqual(record.resumes.map((r) => r.from), [from]);
      assert.match(record.inputs.video.sha256, /^[0-9a-f]{64}$/);
      assert.ok(record.outputs.some((o) => o.name === "model.glb" && o.sha256));
      await api("DELETE", `/jobs/${j.id}`);
    }
    console.log("both resumed in order and finished, nothing was sent twice, and their records say so");
  } finally {
    await app?.kill();
    engine.close();
    fs.rmSync(folder, { recursive: true, force: true });
  }
}

module.exports = { checkResume, startEngine };
