// Upgrade check on a Windows runner: install the previous stable installer, make a project in the layout
// that version wrote, uninstall it, install the candidate over the same folder, and check that the project files
// are unchanged. Then uninstall the candidate and check that the user's data survived.
// It does not start the app or the engine. It covers installer, data and uninstaller behaviour only.
// Usage (Windows): node scripts/smoke-upgrade.cjs <candidate.exe> <previous.exe> <previous SHA-256>
// It uses the real %APPDATA%\poseye-desktop folder, so run it on a CI runner or a test PC.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const [candidateArg, previousArg, previousSha] = process.argv.slice(2);
assert.ok(candidateArg && previousArg && previousSha, "usage: smoke-upgrade.cjs <candidate.exe> <previous.exe> <sha256>");
const candidate = path.resolve(candidateArg);
const previous = path.resolve(previousArg);
const dir = path.join(process.env.TEMP, "poseye-upgrade-smoke");
const exe = path.join(dir, "posEye.exe");
const jobDir = path.join(process.env.APPDATA, "poseye-desktop", "jobs", "job_upgrade_smoke");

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

// The fields of a finished project as 1.0.0 wrote them (same shape as test_earlier_version_projects.py).
function writeV100Project() {
  fs.mkdirSync(jobDir, { recursive: true });
  const job = {
    id: "job_upgrade_smoke", name: "Upgrade smoke", description: "", videoPath: "", srtPath: null,
    preset: "medium", generateMasks: false, stage: "ready", percent: 100, message: "Model ready", error: null,
    errorCode: null, geotagged: true, frameCount: 12, isGeoreferenced: false, georeferencing: null,
    modelStats: { vertices: 8, triangles: 12 }, captureStart: null, captureEnd: null, accuracy: null,
    provenance: null, pauseForGcp: false, gcp: null, nodeodmUuid: "task-1", nodeodmUrl: "http://localhost:3000",
    createdAt: "2026-12-20T10:00:00+00:00", updatedAt: "2026-12-20T10:30:00+00:00", extract: null, fps: 3,
    blurThreshold: null, durationS: 60, durationSeconds: 60, startedAt: "2026-12-20T10:01:00+00:00",
    completedAt: "2026-12-20T10:30:00+00:00", failedAt: null, cancelledAt: null, hasModel: true,
    assets: { glb: true, laz: false, orthophoto: false, dsm: false, dtm: false, report: false },
  };
  fs.writeFileSync(path.join(jobDir, "job.json"), JSON.stringify(job, null, 2));
  fs.writeFileSync(path.join(jobDir, "model.glb"), Buffer.from("glTF\u0002\u0000\u0000\u0000upgrade-smoke", "binary"));
}

(async () => {
  assert.equal(sha256(previous), previousSha.toLowerCase(), "previous installer SHA-256");
  fs.rmSync(jobDir, { recursive: true, force: true });

  // 1. Previous stable version, a project made with it.
  run(previous, ["/S", `/D=${dir}`]);
  assert.ok(fs.existsSync(exe), "previous version installed");
  writeV100Project();
  const before = hashTree(jobDir);
  console.log("previous installed, project written:", Object.keys(before).length, "files");

  // 2. Uninstall the previous version. Project data must stay.
  run(findUninstaller(), ["/S", `_?=${dir}`]);
  assert.ok(!fs.existsSync(exe), "previous version removed");
  assert.deepEqual(hashTree(jobDir), before, "project data after uninstalling the previous version");

  // 3. Install the candidate over the same folder, then check the project is unchanged.
  run(candidate, ["/S", `/D=${dir}`]);
  assert.ok(fs.existsSync(exe), "candidate installed");
  for (const f of ["resources/ffmpeg.exe", "resources/posEye.Orchestrator.exe", "resources/THIRD_PARTY_NOTICES.md"]) {
    assert.ok(fs.existsSync(path.join(dir, f)), `candidate has ${f}`);
  }
  assert.deepEqual(hashTree(jobDir), before, "project data after installing the candidate");
  console.log("candidate installed over the previous version; project unchanged");

  // 4. Uninstall the candidate. Project data must stay.
  run(findUninstaller(), ["/S", `_?=${dir}`]);
  assert.ok(!fs.existsSync(exe), "candidate removed");
  assert.deepEqual(hashTree(jobDir), before, "project data after uninstalling the candidate");

  fs.rmSync(jobDir, { recursive: true, force: true });
  console.log("upgrade check passed");
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
