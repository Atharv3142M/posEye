// Resume and queue in the packaged app with a real NodeODM 3.6.2 engine. The CI runner starts the engine in WSL2
// (scripts/start-nodeodm-wsl.sh), so the app reaches it on 127.0.0.1:3000 as it reaches Docker Desktop's engine.
// Unlike smoke-resume.cjs this uses no stand-in: the engine must produce the model and the frames must be placed.
// Usage (Windows): node scripts/smoke-resume-real.cjs <installer.exe> <clip.mp4> <flight.srt>
// Needs POSEYE_INSTALLER_SHA256 (the installer's SHA-256, checked before it runs). Uses %APPDATA%\poseye-desktop.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { spawn, spawnSync, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const [installerArg, clipArg, srtArg] = process.argv.slice(2);
const installer = path.resolve(installerArg), clip = path.resolve(clipArg), srt = path.resolve(srtArg);
const dir = path.join(process.env.TEMP, "poseye-real"), exe = path.join(dir, "posEye.exe");
const PORT = 9334, ENGINE = "http://127.0.0.1:3000";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const running = () => (execFileSync("tasklist", ["/fo", "csv", "/nh"], { encoding: "utf8" }).match(/^"posEye[^"]*"/gim) || []);
async function until(what, ms, check) {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { const value = await check(); if (value) return value; } catch (err) { last = err; }
    await sleep(1000);
  }
  throw new Error(`${what}: not within ${ms / 1000} s${last ? ` (${last.message})` : ""}`);
}
async function evaluate(url, expression) {
  const ws = new WebSocket(url);
  await new Promise((ok, fail) => { ws.onopen = ok; ws.onerror = () => fail(new Error("no DevTools connection")); });
  const reply = new Promise((ok) => { ws.onmessage = (m) => ok(JSON.parse(m.data)); });
  ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
  const { result } = await reply;
  ws.close();
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}
async function launch() {
  const app = spawn(exe, [`--remote-debugging-port=${PORT}`], { stdio: "inherit" });
  const page = await until("app window", 90000, async () =>
    (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((p) => p.type === "page" && p.url.startsWith("poseye://app/")));
  return { app, evaluate: (expression) => evaluate(page.webSocketDebuggerUrl, expression) };
}
const engineTasks = async () => (await (await fetch(`${ENGINE}/task/list`)).json()).length;

(async () => {
  const hash = crypto.createHash("sha256").update(fs.readFileSync(installer)).digest("hex");
  assert.equal(hash, process.env.POSEYE_INSTALLER_SHA256, "installer SHA-256 does not match the published one");
  const engine = await (await fetch(`${ENGINE}/info`)).json();
  assert.equal(engine.engine, "odm");
  assert.equal(engine.version, "3.6.2");
  const tasksBefore = await engineTasks();

  fs.rmSync(dir, { recursive: true, force: true });
  const setup = spawnSync(installer, ["/S", `/D=${dir}`], { windowsVerbatimArguments: true });
  assert.equal(setup.status, 0, "installer exit code");
  assert.ok(fs.existsSync(exe), "installed posEye.exe");

  let current;
  const start = async () => { current = await launch(); };
  const kill = async () => {
    spawnSync("taskkill", ["/F", "/T", "/PID", String(current.app.pid)]);
    await until("all posEye processes gone", 60000, () => running().length === 0);
  };
  const api = (method, route, body) => current.evaluate(`(async () => {
    const { apiBase, apiToken } = await window.dt.env();
    const r = await fetch(apiBase + ${JSON.stringify(route)}, { method: ${JSON.stringify(method)}, body: ${JSON.stringify(body && JSON.stringify(body))},
      headers: { Authorization: "Bearer " + apiToken, "Content-Type": "application/json" } });
    if (!r.ok) throw new Error(r.status + " " + await r.text());
    return r.json();
  })()`);
  const grant = (paths) => current.evaluate(`window.dt.grantImports(${JSON.stringify(paths)}).then((r) => { if (!r.ok) throw new Error("grant refused: " + r.error); return r; })`);
  const job = (id) => api("GET", `/jobs/${id}`);
  const ready = () => until("engine accepted", 300000, () => current.evaluate("window.dt.getStatus().then((s) => s.phase === 'ready')"));
  const reached = (id, stage, ms = 1800000) => until(`project at "${stage}"`, ms, async () => {
    const now = await job(id);
    if (now.stage === "error") throw new Error(now.error);
    return now.stage === stage && now;
  });
  const pressResume = async (id) => {
    await current.evaluate(`location.hash = "#/processing/${id}"`);
    await until("Resume button", 60000, () => current.evaluate(
      `(() => { const b = [...document.querySelectorAll("button")].find((x) => x.innerText === "Resume"); b?.click(); return Boolean(b); })()`));
    await until("project resumed", 60000, async () => !(await job(id)).resumeFrom);
  };

  try {
    await start();
    await ready();
    await grant([clip, srt]);
    const a = await api("POST", "/jobs", { videoPath: clip, srtPath: srt, preset: "low", name: "real-first" });
    const b = await api("POST", "/jobs", { videoPath: clip, srtPath: srt, preset: "low", name: "real-second" });
    await until("first project 35% into the engine", 1800000, async () => {
      const j = await job(a.id);
      if (j.stage === "error") throw new Error(j.error);
      return j.stage === "reconstructing" && j.percent >= 35;
    });
    assert.match((await job(b.id)).message, /Waiting for 1 other project/);
    assert.equal(await engineTasks() - tasksBefore, 1, "one project at a time in the engine");
    await kill();
    console.log("stopped in the engine with one project waiting");

    await start();
    await ready();
    await grant([clip, srt]);
    assert.deepEqual([(await job(a.id)).resumeFrom, (await job(b.id)).resumeFrom], ["engine", "queue"]);
    await pressResume(a.id);
    await reached(a.id, "reconstructing");
    await pressResume(b.id);
    const done = [await reached(a.id, "ready"), await reached(b.id, "ready")];
    assert.ok(done.every((j) => j.hasModel && j.isGeoreferenced && j.geotagged === j.frameCount && j.frameCount >= 8), JSON.stringify(done));
    // The first project resumed on its own engine task, so the engine got one new task for each project.
    assert.equal(await engineTasks() - tasksBefore, 2, "each project was sent to the engine once");
    const record = JSON.parse(fs.readFileSync(path.join(process.env.APPDATA, "poseye-desktop", "jobs", a.id, "project_manifest.json"), "utf8"));
    assert.ok(record.resumes?.some((r) => r.from === "engine"), "the first project's record names the engine resume");
    console.log(`both projects ready: ${done.map((j) => `${j.name} ${j.frameCount} frames`).join(", ")}`);
    await kill();
  } finally {
    if (current?.app && running().length) await kill().catch(() => {});
    const un = path.join(dir, "Uninstall posEye.exe");
    if (fs.existsSync(un)) spawnSync(un, ["/S"]);
  }
  console.log("real-engine resume and queue passed");
})().catch((err) => { console.error(err); process.exit(1); });
