// Installs the built installer, runs the installed app with its sandbox on, closes it, checks the queue and
// resuming (smoke-resume.cjs), and uninstalls it.
// Usage (Windows): node scripts/smoke-installed.cjs <installer.exe>
// It uses the real %APPDATA%\poseye-desktop folder, so run it on a CI runner or a test PC.
const assert = require("node:assert/strict");
const { spawn, spawnSync, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { checkResume } = require("./smoke-resume.cjs");

const installer = path.resolve(process.argv[2]);
const dir = path.join(process.env.TEMP, "poseye-smoke");
const exe = path.join(dir, "posEye.exe");
const kept = path.join(process.env.APPDATA, "poseye-desktop", "jobs", "smoke-keep.txt");
const PORT = 9333;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const running = () => (execFileSync("tasklist", ["/fo", "csv", "/nh"], { encoding: "utf8" }).match(/^"posEye[^"]*"/gim) || []);
async function until(what, ms, check) {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { const value = await check(); if (value) return value; } catch (err) { last = err; }
    await sleep(500);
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

// Saves a PNG of the app window through the DevTools protocol.
async function capture(url, file) {
  const ws = new WebSocket(url);
  await new Promise((ok, fail) => { ws.onopen = ok; ws.onerror = () => fail(new Error("no DevTools connection")); });
  const reply = new Promise((ok) => { ws.onmessage = (m) => ok(JSON.parse(m.data)); });
  ws.send(JSON.stringify({ id: 2, method: "Page.captureScreenshot", params: { format: "png" } }));
  const { result } = await reply;
  ws.close();
  fs.writeFileSync(file, Buffer.from(result.data, "base64"));
}

async function launch() {
  const app = spawn(exe, [`--remote-debugging-port=${PORT}`], { stdio: "inherit" });
  const page = await until("app window", 60000, async () =>
    (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((p) => p.type === "page" && p.url.startsWith("poseye://app/")));
  return { app, evaluate: (expression) => evaluate(page.webSocketDebuggerUrl, expression), capture: (file) => capture(page.webSocketDebuggerUrl, file) };
}

(async () => {
  assert.deepEqual(running(), [], "close posEye first");
  fs.mkdirSync(path.dirname(kept), { recursive: true });
  fs.writeFileSync(kept, "user data");

  // NSIS needs /D last and unquoted.
  const setup = spawnSync(installer, ["/S", `/D=${dir}`], { windowsVerbatimArguments: true });
  assert.equal(setup.status, 0, "installer exit code");
  for (const f of ["posEye.exe", "resources/ffmpeg.exe", "resources/posEye.Orchestrator.exe", "resources/LICENSE.txt", "resources/THIRD_PARTY_NOTICES.md"]) {
    assert.ok(fs.existsSync(path.join(dir, f)), `installed: ${f}`);
  }
  console.log("installed");

  const { app, evaluate } = await launch();
  const text = await until("rendered interface", 30000, () => evaluate("document.querySelector('main')?.innerText"));
  assert.match(text, /New project/);
  const health = await until("backend", 60000, async () => { const r = await fetch("http://127.0.0.1:8765/health"); return r.ok && r.json(); });
  // The engine is not what this smoke test checks: the engine has its own tests, and a CI runner
  // normally has no Docker engine to start. Record the engine's state for the log, but wait at most
  // 90 s for it to settle. Before this bound, a runner without Docker held the run for the whole
  // 300 s while the app worked through its own Docker start attempts.
  const status = await (async () => {
    const end = Date.now() + 20000;
    let s = null;
    while (Date.now() < end) {
      try {
        s = await evaluate("window.dt.getStatus()");
        if (!/^(starting|api|api_ready|setup_checking|docker_starting|nodeodm_(starting|pulling|loading|waiting))$/.test(s.phase)) break;
      } catch (err) { s = { phase: "unreadable", error: err.message }; }
      await sleep(500);
    }
    return s;
  })();
  console.log("backend:", JSON.stringify(health).slice(0, 300));
  console.log("engine setup:", JSON.stringify(status));
  console.log("processes:", running().join(" "));

  const exited = new Promise((r) => app.on("exit", r));
  await evaluate("window.close()").catch(() => {});
  await Promise.race([exited, sleep(20000).then(() => { throw new Error("app did not exit after its window closed"); })]);
  await until("all posEye processes gone", 20000, () => running().length === 0);
  console.log("closed, no process left");

  await checkResume({
    // The test clip is made by the full test-generator build when CI sets it; the app itself runs the packaged ffmpeg.
    ffmpeg: process.env.POSEYE_TEST_FFMPEG || path.join(dir, "resources", "ffmpeg.exe"), folder: path.join(process.env.TEMP, "poseye-smoke-input"), until,
    shotPath: path.join(process.env.RUNNER_TEMP || process.env.TEMP, "poseye-viewer-3d.png"),
    launch: async () => {
      const { app, evaluate, capture } = await launch();
      const kill = async () => {
        spawnSync("taskkill", ["/F", "/T", "/PID", String(app.pid)]);
        await until("all posEye processes gone", 20000, () => running().length === 0);
      };
      return { evaluate, kill, capture };
    },
  });

  spawnSync(path.join(dir, "Uninstall posEye.exe"), ["/S"]);
  await until("uninstall", 60000, () => !fs.existsSync(exe));
  assert.equal(fs.readFileSync(kept, "utf8"), "user data", "uninstall keeps projects");
  fs.unlinkSync(kept);
  console.log("uninstalled, project folder kept");
})().catch((err) => { console.error(err); process.exit(1); });
