const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("node:http");
const { waitForDocker, pullImage, createEngineSetup, cancelledError } = require("../electron/docker_startup.cjs");
const { planNodeOdm, provisionNodeOdm, DEFAULT_CPU_IMAGE, DEFAULT_GPU_IMAGE } = require("../electron/nodeodm_plan.cjs");

function server(t, handler) {
  const srv = http.createServer(handler);
  return new Promise((resolve) => srv.listen(0, "127.0.0.1", () => {
    t.after(() => { srv.closeAllConnections(); srv.close(); });
    resolve(`tcp://127.0.0.1:${srv.address().port}`);
  }));
}

test("cancelling while Docker is starting stops the wait at once with a retryable phase", async () => {
  const controller = new AbortController();
  let probes = 0;
  let elapsed = 0;
  await assert.rejects(waitForDocker({
    probe: async () => { probes++; if (probes === 2) controller.abort(); return false; },
    sleep: async (ms) => { elapsed += ms; },
    now: () => elapsed,
    timeoutMs: 240000,
    signal: controller.signal,
  }), (err) => err.phase === "setup_cancelled" && /Retry setup/.test(err.message));
  assert.equal(probes, 2, "no probe runs after cancellation");
});

test("a pull that is already cancelled never contacts Docker", async (t) => {
  let requests = 0;
  const endpoint = await server(t, (_req, res) => { requests++; res.end(); });
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(pullImage({ endpoint, image: "x/y:1", signal: controller.signal }), { phase: "setup_cancelled" });
  assert.equal(requests, 0);
});

test("cancelling mid-download closes the connection so Docker drops the partial pull", async (t) => {
  let closed;
  const closedSeen = new Promise((r) => { closed = r; });
  const endpoint = await server(t, (_req, res) => {
    res.on("close", closed);
    res.write('{"id":"a","status":"Downloading","progressDetail":{"current":1,"total":10}}\n');
  });
  const controller = new AbortController();
  const pulling = pullImage({ endpoint, image: "x/y:1", signal: controller.signal, stallMs: 60000 });
  setTimeout(() => controller.abort(), 50);
  await assert.rejects(pulling, { phase: "setup_cancelled" });
  await closedSeen;
});

test("createEngineSetup: cancel reports one cancelled state, not an error, and a retry starts fresh", async () => {
  const statuses = [];
  const errors = [];
  let provisioned = 0;
  const setup = createEngineSetup({
    updateStatus: (phase) => statuses.push(phase),
    onError: (m) => errors.push(m),
    provision: async () => { provisioned++; },
  });
  const first = setup();
  setup.cancel();
  assert.deepEqual(await first, { ok: false, error: cancelledError().message, cancelled: true });
  assert.deepEqual(statuses, ["setup_checking", "setup_cancelled"]);
  assert.deepEqual(errors, [], "a user's cancel is not logged as a warning");

  assert.deepEqual(await setup(), { ok: true }, "Retry after cancel runs the setup again");
  assert.equal(provisioned, 1, "a cancel before the attempt starts never reaches provisioning; the retry does");
});

test("createEngineSetup: cancel while provisioning is waiting stops that wait", async () => {
  const statuses = [];
  let release;
  const setup = createEngineSetup({
    updateStatus: (phase) => statuses.push(phase),
    provision: ({ signal }) => new Promise((_r, reject) => {
      release = () => reject(cancelledError());
      signal.addEventListener("abort", release, { once: true });
    }),
  });
  const pending = setup();
  await new Promise((r) => setTimeout(r, 10));
  setup.cancel();
  assert.equal((await pending).cancelled, true);
  assert.equal(statuses.at(-1), "setup_cancelled");
});

test("a GPU pull that is cancelled does not fall back to pulling the CPU image", async () => {
  const pulled = [];
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => true,
    imageLocal: async () => false,
    pullImage: async (image) => { pulled.push(image); throw cancelledError(); },
    removeContainer: async () => {},
    createContainer: async () => {},
  };
  await assert.rejects(planNodeOdm(ops, { gpuPreferred: true }), { phase: "setup_cancelled" });
  assert.deepEqual(pulled, [DEFAULT_GPU_IMAGE]);
});

test("a cancelled wait for a reused container does not recreate the user's container", async () => {
  const removed = [];
  const ops = {
    inspectContainer: async () => ({ name: "poseye-nodeodm", status: "running", image: DEFAULT_CPU_IMAGE, labels: { "org.posEye.managed": "true" }, hasGpu: false, publicPort: false }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (name) => { removed.push(name); },
    createContainer: async () => {},
    waitReady: async () => { throw cancelledError(); },
  };
  await assert.rejects(provisionNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" }), { phase: "setup_cancelled" });
  assert.deepEqual(removed, []);
});

test("an unresponsive reused container is still recreated when setup is not cancelled", async () => {
  const removed = [];
  let waits = 0;
  const ops = {
    inspectContainer: async () => ({ name: "poseye-nodeodm", status: "running", image: DEFAULT_CPU_IMAGE, labels: { "org.posEye.managed": "true" }, hasGpu: false, publicPort: false }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (name) => { removed.push(name); },
    createContainer: async () => {},
    waitReady: async () => { if (++waits === 1) throw new Error("timed out"); },
  };
  await provisionNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" });
  assert.deepEqual(removed, ["poseye-nodeodm"]);
});
