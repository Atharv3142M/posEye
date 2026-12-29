const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { withDockerOnPath, findDockerDesktop, trackPull, pullImage, explainEngineError, waitForDocker } = require("../electron/docker_startup.cjs");
const { buildDockerRunArgs, planNodeOdm, provisionNodeOdm, DEFAULT_CPU_IMAGE, IMAGE_DIGESTS } = require("../electron/nodeodm_plan.cjs");
const { isPortInUse, saveStream } = require("../electron/main.cjs");

const ENV = { ProgramFiles: "C:\\Program Files", LOCALAPPDATA: "C:\\Users\\u\\AppData\\Local" };

test("Docker installed while posEye is open is found without a restart, in machine and per-user locations", () => {
  const dirs = withDockerOnPath("C:\\Windows", ENV).split(";");
  assert.equal(dirs[0], "C:\\Windows");
  assert.ok(dirs.includes("C:\\Program Files\\Docker\\Docker\\resources\\bin"));
  assert.ok(dirs.includes("C:\\Users\\u\\AppData\\Local\\Programs\\DockerDesktop\\resources\\bin"));
  assert.equal(withDockerOnPath(dirs.join(";"), ENV), dirs.join(";"), "adding twice changes nothing");

  const perUser = "C:\\Users\\u\\AppData\\Local\\Programs\\DockerDesktop\\Docker Desktop.exe";
  assert.equal(findDockerDesktop(ENV, (p) => p === perUser), perUser);
  assert.equal(findDockerDesktop(ENV, () => false), null);
});

test("Windows container mode fails at once instead of waiting out the startup timeout", async () => {
  let slept = 0;
  await assert.rejects(waitForDocker({
    probe: async () => { throw Object.assign(new Error("Windows containers"), { phase: "docker_windows_mode" }); },
    sleep: async (ms) => { slept += ms; },
  }), { phase: "docker_windows_mode" });
  assert.equal(slept, 0);
});

test("the engine is published on loopback only, and an exposed managed container is replaced", async () => {
  const args = buildDockerRunArgs({ port: 3000 });
  assert.equal(args[args.indexOf("-p") + 1], "127.0.0.1:3000:3000");

  const removed = [];
  const ops = {
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async () => {},
    inspectContainer: async () => ({ name: "poseye-nodeodm", status: "running", image: DEFAULT_CPU_IMAGE, labels: {}, publicPort: true }),
  };
  assert.equal((await planNodeOdm(ops)).action, "upgraded");
  assert.deepEqual(removed, ["poseye-nodeodm"]);
});

test("a running but unresponsive managed container is recreated once; a new one that fails is reported", async () => {
  const events = [];
  let container = { name: "poseye-nodeodm", status: "running", image: DEFAULT_CPU_IMAGE, labels: {} };
  let healthy = false;
  const ops = {
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    inspectContainer: async () => container,
    removeContainer: async () => { events.push("remove"); container = null; },
    createContainer: async () => { events.push("create"); healthy = true; },
    waitReady: async () => { events.push("wait"); if (!healthy) throw new Error("not ready"); },
  };
  await provisionNodeOdm(ops);
  assert.deepEqual(events, ["wait", "remove", "create", "wait"]);

  container = null; healthy = false; events.length = 0;
  ops.createContainer = async () => { events.push("create"); };
  await assert.rejects(provisionNodeOdm(ops), /not ready/);
  assert.deepEqual(events, ["create", "wait"]);
});

test("pull progress is a percentage only once every layer size is known", () => {
  const layers = new Map();
  trackPull(layers, { id: "3.6.2", status: "Pulling from opendronemap/nodeodm" });
  trackPull(layers, { id: "a", status: "Pulling fs layer" });
  trackPull(layers, { id: "b", status: "Pulling fs layer" });
  let p = trackPull(layers, { id: "a", status: "Downloading", progressDetail: { current: 50, total: 100 } });
  assert.deepEqual(p, { downloaded: 50, total: null, percent: null });
  p = trackPull(layers, { id: "b", status: "Downloading", progressDetail: { current: 0, total: 300 } });
  assert.deepEqual(p, { downloaded: 50, total: 400, percent: 12 });
  p = trackPull(layers, { id: "a", status: "Download complete", progressDetail: {} });
  assert.equal(p.downloaded, 100);
  p = trackPull(layers, { id: "a", status: "Extracting", progressDetail: { current: 10, total: 100 } });
  assert.equal(p.downloaded, 100, "extracting must not lower the downloaded total");
});

function engine(t, handler) {
  const server = http.createServer(handler);
  t.after(() => { server.closeAllConnections(); server.close(); });
  return new Promise((r) => server.listen(0, "127.0.0.1", () => r(`tcp://127.0.0.1:${server.address().port}`)));
}

test("pullImage reports progress, tolerates split JSON lines, and surfaces a mid-stream error", async (t) => {
  const ok = await engine(t, (req, res) => {
    assert.equal(req.method, "POST");
    assert.equal(req.url, "/images/create?fromImage=opendronemap%2Fnodeodm&tag=3.6.2");
    res.write('{"id":"a","status":"Pulling fs layer"}\n{"id":"a","status":"Downl');
    setTimeout(() => res.end('oading","progressDetail":{"current":5,"total":10}}\n'), 10);
  });
  const seen = [];
  await pullImage({ endpoint: ok, image: "opendronemap/nodeodm:3.6.2", onProgress: (p) => seen.push(p.percent) });
  assert.deepEqual(seen, [null, 50]);

  const digest = IMAGE_DIGESTS[DEFAULT_CPU_IMAGE];
  assert.match(digest, /^sha256:[0-9a-f]{64}$/);
  let asked;
  const pinned = await engine(t, (req, res) => { asked = new URL(req.url, "http://x").searchParams.get("tag"); res.end(); });
  await pullImage({ endpoint: pinned, image: DEFAULT_CPU_IMAGE, digest });
  assert.equal(asked, digest, "the engine is downloaded by digest, not by a tag that can move");

  const bad = await engine(t, (_req, res) => res.end('{"errorDetail":{"message":"unexpected EOF"},"error":"unexpected EOF"}\n'));
  await assert.rejects(pullImage({ endpoint: bad, image: "x/y:1" }), /unexpected EOF/);

  const missing = await engine(t, (_req, res) => { res.statusCode = 404; res.end('{"message":"manifest unknown"}'); });
  await assert.rejects(pullImage({ endpoint: missing, image: "x/y:1" }), /manifest unknown/);
});

test("a slow pull outlives the stall limit while data arrives; a silent one is stopped and disconnected", async (t) => {
  // Each chunk arrives 60 ms after the last, well inside the 500 ms stall limit, and the whole pull takes
  // about 720 ms, so it outlives the limit only if data keeps arriving. The margin absorbs a busy test machine.
  const slow = await engine(t, (_req, res) => {
    let n = 0;
    const timer = setInterval(() => {
      res.write(`{"id":"a","status":"Downloading","progressDetail":{"current":${++n},"total":12}}\n`);
      if (n === 12) { clearInterval(timer); res.end(); }
    }, 60);
  });
  await pullImage({ endpoint: slow, image: "x/y:1", stallMs: 500 });

  let disconnected;
  const closed = new Promise((r) => { disconnected = r; });
  const silent = await engine(t, (_req, res) => { res.on("close", disconnected); res.write('{"status":"Pulling"}\n'); });
  await assert.rejects(pullImage({ endpoint: silent, image: "x/y:1", stallMs: 80 }), /no data/i);
  await closed; // Docker cancels a pull when its client disconnects, so Retry never duplicates one.
});

test("engine failures map to a phase and an action", () => {
  for (const [raw, phase] of [
    ["Get \"https://registry-1.docker.io/v2/\": dial tcp: lookup registry-1.docker.io: no such host", "nodeodm_offline"],
    ["net/http: TLS handshake timeout", "nodeodm_offline"],
    ["unexpected EOF", "nodeodm_offline"],
    ["write /var/lib/docker/tmp/x: no space left on device", "disk_full"],
    ["Bind for 127.0.0.1:3000 failed: port is already allocated", "port_conflict"],
    ["ports are not available: exposing port TCP 127.0.0.1:3000", "port_conflict"],
    ["something unforeseen", "nodeodm_error"],
  ]) {
    const err = explainEngineError(new Error(raw));
    assert.equal(err.phase, phase, raw);
    assert.match(err.message, /retry setup/i);
  }
  const known = Object.assign(new Error("Install Docker"), { phase: "docker_missing" });
  assert.equal(explainEngineError(known), known);
});

test("a port held on all interfaces counts as in use", async (t) => {
  const server = net.createServer();
  await new Promise((r) => server.listen(0, "0.0.0.0", r));
  const { port } = server.address();
  t.after(() => server.close());
  assert.equal(await isPortInUse(port), true);
});

test("a failed export keeps the file it would have replaced", async (t) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "poseye-export-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const dest = path.join(dir, "model.glb");
  fs.writeFileSync(dest, "previous export");

  const broken = new ReadableStream({ start(c) { c.enqueue(Buffer.from("half")); }, pull(c) { c.error(new Error("connection lost")); } });
  await assert.rejects(saveStream(dest, broken), /connection lost/);
  assert.equal(fs.readFileSync(dest, "utf8"), "previous export");
  assert.deepEqual(fs.readdirSync(dir), ["model.glb"], "no partial file is left behind");

  await saveStream(dest, new Blob(["new export"]).stream());
  assert.equal(fs.readFileSync(dest, "utf8"), "new export");
});
