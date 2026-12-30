// First launch of the installed app with Docker Engine in WSL2 (not Docker Desktop), on a hosted Windows runner.
// Scenario "ready": image absent, network up, one launch, wait for Engine ready.
// Scenario "cut": image absent, network cut during the image download, then restored, and Retry setup pressed
// in the same running app. Each scenario writes its status changes to the log, so the record shows the path.
// Usage (Windows): node scripts/first-launch-wsl.cjs <installer.exe> <sha256> <scenario>
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { spawn, spawnSync, execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const [installerArg, expectedSha, scenario] = process.argv.slice(2);
const installer = path.resolve(installerArg);
const dir = path.join(process.env.TEMP, "poseye-firstlaunch-" + scenario);
const exe = path.join(dir, "posEye.exe");
const PORT = 9335, ENGINE = "http://127.0.0.1:3000";
const logFile = path.join(process.env.RUNNER_TEMP || process.cwd(), `first-launch-${process.argv[4] || "run"}.log`);
const log = (...a) => { const line = [new Date().toISOString(), ...a].join(" "); console.log(line); fs.appendFileSync(logFile, line + "\n"); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const wsl = (cmd) => spawnSync("wsl", ["-d", "Ubuntu", "-u", "root", "--", "bash", "-c", cmd], { encoding: "utf8" });
// The checkout is on the same drive as the runner's workspace; WSL sees it under /mnt.
const helper = (() => { const w = process.env.GITHUB_WORKSPACE || process.cwd(); return "/mnt/" + w[0].toLowerCase() + w.slice(2).replace(/\\/g, "/") + "/scripts/wsl-docker-engine.sh"; })();
const engineCmd = (arg) => { const r = wsl(`sed -i 's/\\r$//' '${helper}' && bash '${helper}' ${arg}`); return `${r.stdout || ""}${r.stderr || ""}`.trim(); };
const running = () => (execFileSync("tasklist", ["/fo", "csv", "/nh"], { encoding: "utf8" }).match(/^"posEye[^"]*"/gim) || []);

// Every call has a time limit: a DevTools call that never answers must not hold the whole job.
const withLimit = (p, ms, what) => Promise.race([p, new Promise((_, fail) => setTimeout(() => fail(new Error(`${what} timed out after ${ms / 1000} s`)), ms))]);
async function evaluate(url, expression) {
  const ws = new WebSocket(url);
  await withLimit(new Promise((ok, fail) => { ws.onopen = ok; ws.onerror = () => fail(new Error("no DevTools connection")); }), 15000, "DevTools connect");
  const reply = new Promise((ok) => { ws.onmessage = (m) => ok(JSON.parse(m.data)); });
  ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
  const { result } = await withLimit(reply, 30000, "DevTools evaluate");
  ws.close();
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}

(async () => {
  const hash = crypto.createHash("sha256").update(fs.readFileSync(installer)).digest("hex");
  assert.equal(hash, expectedSha, "installer SHA-256 does not match the published one");
  assert.deepEqual(running(), [], "no posEye running before the test");
  fs.rmSync(dir, { recursive: true, force: true });
  const setup = spawnSync(installer, ["/S", `/D=${dir}`], { windowsVerbatimArguments: true });
  assert.equal(setup.status, 0, "installer exit code");

  // The app's docker CLI talks to the WSL engine. Nothing else on this machine is Docker Desktop.
  const env = { ...process.env, DOCKER_HOST: "tcp://127.0.0.1:2375" };
  const app = spawn(exe, [`--remote-debugging-port=${PORT}`], { stdio: "inherit", env });
  const page = await (async () => {
    const end = Date.now() + 120000;
    while (Date.now() < end) {
      try {
        const p = (await (await fetch(`http://127.0.0.1:${PORT}/json`)).json()).find((x) => x.type === "page" && x.url.startsWith("poseye://app/"));
        if (p) return p;
      } catch {}
      await sleep(1000);
    }
    throw new Error("app window did not open");
  })();
  const status = () => evaluate(page.webSocketDebuggerUrl, "window.dt.getStatus().then((s) => JSON.stringify(s))").then(JSON.parse);
  log("app window open");

  // Record every change of phase and message, with a time, until the engine is ready or the time runs out.
  let last = "";
  const watch = async (ms, stopWhen) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      const s = await status().catch((e) => ({ phase: "unreadable", message: e.message }));
      const line = `${s.phase} | ${s.message}`;
      if (line !== last) { log("status:", line); last = line; }
      if (stopWhen(s)) return s;
      await sleep(3000);
    }
    return last;
  };

  try {
    const absent = engineCmd("image-absent");
    log("image:", absent);
    assert.match(absent, /nodeodm images left: 0/, "the NodeODM image must be absent before the test");
    if (scenario === "cut") {
      log("network:", engineCmd("cut"));
      // Wait until the app reports that the download failed (or 15 minutes).
      const failed = await watch(15 * 60000, (s) => /offline|error|stopped|disk|port|missing|timeout|cancel/.test(s.phase));
      log("first launch ended at:", JSON.stringify(failed));
      log("restoring the network, then Retry setup in the same app window");
      log("network:", engineCmd("restore"));
      await evaluate(page.webSocketDebuggerUrl, "window.dt.retryEngineSetup().catch((e) => console.error(e)); true"); // the setup runs for minutes: do not wait for it here
    }
    const done = await watch(40 * 60000, (s) => s.phase === "ready");
    assert.equal(done.phase, "ready", `engine ready (last status: ${JSON.stringify(done)})`);
    const info = await (await fetch(`${ENGINE}/info`)).json();
    log("engine answered:", JSON.stringify({ engine: info.engine, version: info.version }));
    assert.equal(info.version, "3.6.2");
    log("RESULT", scenario, "engine ready without restarting posEye");
  } finally {
    spawnSync("taskkill", ["/F", "/T", "/PID", String(app.pid)]);
  }
})().catch((err) => { log("RESULT", scenario, "FAILED:", err.message); process.exitCode = 1; });
