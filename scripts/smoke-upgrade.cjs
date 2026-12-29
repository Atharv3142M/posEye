// Upgrade check on a Windows runner, with a project that a released version made with its own engine run.
// 1. Installs the previous stable installer, writes a settings file, and runs it with a stand-in engine (smoke-resume.cjs)
//    to make a real project: a georeferenced model, orthophoto and heights made by that version's own pipeline.
// 2. Runs this build's installer over the installed previous version, as an upgrading user would, and checks the project files are unchanged.
// 3. Starts this build and checks, through its API, that the project is still listed as finished with the same results,
//    and that the settings file is unchanged. Then closes it, uninstalls it, and checks that the project data survived.
// The engine is a stand-in, so the outputs come from the stand-in's files, not from a real reconstruction.
// Usage (Windows): node scripts/smoke-upgrade.cjs <candidate.exe> <previous.exe> <previous SHA-256>
// It uses the real %APPDATA%\poseye-desktop folder, so run it on a CI runner or a test PC. It restores the settings file
// it found there, and deletes only the project it made.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { execFileSync, spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");
const { startEngine } = require("./smoke-resume.cjs");

const [candidateArg, previousArg, previousSha] = process.argv.slice(2);
assert.ok(candidateArg && previousArg && previousSha, "usage: smoke-upgrade.cjs <candidate.exe> <previous.exe> <sha256>");
const candidate = path.resolve(candidateArg);
const previous = path.resolve(previousArg);
const dir = path.join(process.env.TEMP, "poseye-upgrade-smoke");
const exe = path.join(dir, "posEye.exe");
const input = path.join(process.env.TEMP, "poseye-upgrade-input");
const appData = path.join(process.env.APPDATA, "poseye-desktop");
const prefsFile = path.join(appData, "preferences.json");
const logDir = process.env.RUNNER_TEMP || process.env.TEMP;
const API = "http://127.0.0.1:8765";
const TOKEN = "upgrade-smoke-token"; // the app and the API share this through DT_API_TOKEN, so no DevTools is needed
const ENGINE_PORT = 3000;
const PROJECT_NAME = "Upgrade smoke";
const PREFS = { gpu: false }; // a setting the user changed, which must survive both upgrades

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sha256 = (file) => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const hashTree = (root) => {
  const out = {};
  const walk = (d) => {
    for (const name of fs.readdirSync(d)) {
      const p = path.join(d, name);
      if (fs.statSync(p).isDirectory()) walk(p);
      else out[path.relative(root, p)] = sha256(p);
    }
  };
  walk(root);
  return out;
};
const running = () => execFileSync("tasklist", ["/fo", "csv", "/nh"], { encoding: "utf8" })
  .split(/\r?\n/).filter((line) => /^"posEye/i.test(line)).map((line) => line.split(",").map((f) => f.replace(/"/g, "")));
async function until(what, ms, check) {
  const end = Date.now() + ms;
  let last;
  while (Date.now() < end) {
    try { const value = await check(); if (value) return value; } catch (err) { last = err; }
    await sleep(500);
  }
  throw new Error(`${what}: not within ${ms / 1000} s${last ? ` (${last.message})` : ""}`);
}

function run(installer, args) {
  const r = spawnSync(installer, args, { windowsVerbatimArguments: true, timeout: 600000 });
  assert.equal(r.status, 0, `${path.basename(installer)} exit code (${r.error ? r.error.message : `signal ${r.signal}`})`);
}

// electron-builder names the uninstaller after the product or the installer, so find it instead of guessing.
function findUninstaller() {
  const names = fs.readdirSync(dir).filter((n) => /^uninstall.*\.exe$/i.test(n));
  assert.equal(names.length, 1, `one uninstaller in ${dir}, found: ${fs.readdirSync(dir).join(", ")}`);
  return path.join(dir, names[0]);
}

// Starts the installed app with its API on a known token. Its output goes to a log file for a failed run.
function startApp(label) {
  const log = fs.openSync(path.join(logDir, `poseye-upgrade-${label}.log`), "w");
  const app = spawn(exe, [], { stdio: ["ignore", log, log], env: { ...process.env, DT_API_TOKEN: TOKEN } });
  return app;
}

async function api(method, route, body) {
  const r = await fetch(API + route, {
    method,
    headers: { Authorization: `Bearer ${TOKEN}`, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`${method} ${route}: ${r.status} ${await r.text()}`);
  return r.headers.get("content-type")?.includes("json") ? r.json() : Buffer.from(await r.arrayBuffer());
}

async function waitForApi(label) {
  await until(`${label}: backend`, 90000, async () => (await fetch(`${API}/health`)).ok);
}

// Kills every posEye process by id, then waits until none is left.
async function stopApp(label) {
  for (const [, pid] of running()) spawnSync("taskkill", ["/F", "/T", "/PID", pid]);
  await until(`${label}: all posEye processes gone`, 30000, () => running().length === 0);
}

// Waits for the project the app made to finish, and returns the fields that must survive an upgrade.
const keep = (job) => ({
  name: job.name, stage: job.stage, percent: job.percent, frameCount: job.frameCount, geotagged: job.geotagged,
  isGeoreferenced: job.isGeoreferenced, hasModel: job.hasModel, assets: job.assets, modelStats: job.modelStats,
});

async function makeProject(engine) {
  fs.mkdirSync(input, { recursive: true });
  const video = path.join(input, "flight.mp4"), srt = path.join(input, "flight.srt");
  const ffmpeg = process.env.POSEYE_TEST_FFMPEG || path.join(dir, "resources", "ffmpeg.exe");
  execFileSync(ffmpeg, ["-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x480:rate=10:duration=6", "-vf", "crop=640:480:x=200*t:y=0", video]);
  fs.writeFileSync(srt, Array.from({ length: 6 }, (_, i) =>
    `${i + 1}\n00:00:0${i},000 --> 00:00:0${i + 1},000\n[latitude: 48.00${i}000] [longitude: 11.000000] [rel_alt: 40.0 abs_alt: 500.0]\n`).join("\n"));
  // The project is accepted only once the engine answers, so wait for the app to report it.
  let health = null;
  await until("engine answers", 180000, async () => {
    health = await (await fetch(`${API}/health`)).json();
    return health?.nodeodm?.ok === true;
  }).catch((err) => { throw new Error(`${err.message}; last health ${JSON.stringify(health).slice(0, 400)}`); });
  const created = await api("POST", "/jobs", { videoPath: video, srtPath: srt, preset: "low", name: PROJECT_NAME });
  // The stand-in reports 40% until finish() is called, so the project would wait for ever. Let it finish now.
  engine.finish();
  let last = null;
  const job = await until("project finished", 480000, async () => {
    last = await api("GET", `/jobs/${created.id}`);
    if (last.stage === "error") throw new Error(`project failed: ${last.error}`);
    return last.stage === "ready" && last;
  }).catch((err) => {
    // Diagnostics for a timeout: the project's last state and the end of the previous version's log.
    const logFile = path.join(logDir, "poseye-upgrade-previous.log");
    const tail = fs.existsSync(logFile) ? fs.readFileSync(logFile, "utf8").slice(-3000) : "(no log)";
    throw new Error(`${err.message}; health ${JSON.stringify(health).slice(0, 300)}; last project ${JSON.stringify(last).slice(0, 600)}; app log end: ${tail}`);
  });
  assert.ok(job.hasModel && job.isGeoreferenced, `the project made by the previous version is complete: ${JSON.stringify(keep(job))}`);
  return job;
}

(async () => {
  assert.equal(sha256(previous), previousSha.toLowerCase(), "previous installer SHA-256");
  assert.deepEqual(running(), [], "close posEye first");
  const prefsBefore = fs.existsSync(prefsFile) ? fs.readFileSync(prefsFile) : null;
  const engine = await startEngine(ENGINE_PORT);
  let jobId = null, jobFolder = null;
  try {
    // 1. The previous stable version makes a project with its own pipeline.
    run(previous, ["/S", `/D=${dir}`]);
    assert.ok(fs.existsSync(exe), "previous version installed");
    fs.mkdirSync(appData, { recursive: true });
    fs.writeFileSync(prefsFile, JSON.stringify(PREFS));
    let app = startApp("previous");
    await waitForApi("previous");
    const made = await makeProject(engine);
    jobId = made.id;
    jobFolder = path.join(appData, "jobs", jobId);
    const expected = keep(made);
    const modelBefore = crypto.createHash("sha256").update(await api("GET", `/jobs/${jobId}/assets/model.glb`)).digest("hex");
    await stopApp("previous");
    const before = hashTree(jobFolder);
    console.log("previous version made a project:", JSON.stringify(expected), Object.keys(before).length, "files");

    // 2. Run the candidate installer over the installed previous version, as a user upgrading would. The installer
    //    itself replaces the old version. Project data and settings must be unchanged after it.
    assert.deepEqual(hashTree(jobFolder), before, "project data before the upgrade");
    assert.deepEqual(fs.readFileSync(prefsFile), Buffer.from(JSON.stringify(PREFS)), "settings before the upgrade");
    run(candidate, ["/S", `/D=${dir}`]);
    assert.ok(fs.existsSync(exe), "candidate installed");
    for (const f of ["resources/ffmpeg.exe", "resources/posEye.Orchestrator.exe", "resources/THIRD_PARTY_NOTICES.md"]) {
      assert.ok(fs.existsSync(path.join(dir, f)), `candidate has ${f}`);
    }
    assert.deepEqual(hashTree(jobFolder), before, "project data after installing the candidate over the previous version");
    assert.deepEqual(fs.readFileSync(prefsFile), Buffer.from(JSON.stringify(PREFS)), "settings after installing the candidate");
    console.log("candidate installed over the previous version; project files unchanged");

    // 4. The candidate opens the project and shows the same results.
    app = startApp("candidate");
    await waitForApi("candidate");
    const listed = await api("GET", "/jobs");
    assert.ok(listed.some((j) => j.id === jobId), "the project is listed after the upgrade");
    const after = await api("GET", `/jobs/${jobId}`);
    assert.deepEqual(keep(after), expected, "project fields after the upgrade");
    const modelAfter = crypto.createHash("sha256").update(await api("GET", `/jobs/${jobId}/assets/model.glb`)).digest("hex");
    assert.equal(modelAfter, modelBefore, "model after the upgrade is the same file");
    assert.deepEqual(fs.readFileSync(prefsFile), Buffer.from(JSON.stringify(PREFS)), "settings after the upgrade");
    console.log("candidate opened the project with its results and settings");
    await stopApp("candidate");

    // 5. Uninstall the candidate. Project data and settings must stay.
    run(findUninstaller(), ["/S", `_?=${dir}`]);
    assert.ok(!fs.existsSync(exe), "candidate removed");
    for (const [file, digest] of Object.entries(before)) {
      if (file === "job.json") continue; // the app may save the project's state when it opens it
      assert.equal(sha256(path.join(jobFolder, file)), digest, `${file} after uninstalling the candidate`);
    }
    console.log("upgrade check passed");
  } catch (err) {
    console.error(err);
    process.exitCode = 1;
  } finally {
    for (const [, pid] of running()) spawnSync("taskkill", ["/F", "/T", "/PID", pid]);
    engine.close();
    if (jobFolder) fs.rmSync(jobFolder, { recursive: true, force: true });
    if (prefsBefore) fs.writeFileSync(prefsFile, prefsBefore);
    else fs.rmSync(prefsFile, { force: true });
    fs.rmSync(input, { recursive: true, force: true });
  }
})();
