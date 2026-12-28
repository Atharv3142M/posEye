// Section 4.1 test matrix for the one-launch Docker + NodeODM lifecycle (issue #13).
// Tests marked [real daemon] run against a Docker engine on this machine and are skipped when none answers.
// Tests marked [mocked] drive the state machine with fake Docker operations; they do not prove Docker Desktop behaviour.
const test = require("node:test");
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { pullImage, explainEngineError, waitForDocker, createEngineSetup, cancelledError } = require("../electron/docker_startup.cjs");
const { planNodeOdm, provisionNodeOdm, DEFAULT_CPU_IMAGE, DEFAULT_GPU_IMAGE, MANAGED_LABEL_KEY } = require("../electron/nodeodm_plan.cjs");

const ENDPOINT = process.env.POSEYE_TEST_DOCKER_ENDPOINT || "tcp://127.0.0.1:2375";
function daemonAnswers() {
  try {
    execFileSync("docker", ["-H", ENDPOINT, "info", "--format", "{{.OSType}}"], { stdio: "pipe", timeout: 8000 });
    return true;
  } catch { return false; }
}
const HAS_DAEMON = daemonAnswers();
const realTest = (name, fn) => test(`[real daemon] ${name}`, { skip: HAS_DAEMON ? false : `no Docker engine at ${ENDPOINT}` }, fn);
const mockTest = (name, fn) => test(`[mocked] ${name}`, fn);

function managed(extra = {}) {
  return { name: "poseye-nodeodm", status: "running", image: DEFAULT_CPU_IMAGE, labels: { [MANAGED_LABEL_KEY]: "true" }, hasGpu: false, publicPort: false, ...extra };
}

realTest("image absent: a real pull completes and the image is then local", async () => {
  const image = "alpine:3.20";
  const seen = [];
  await pullImage({ endpoint: ENDPOINT, image, onProgress: (p) => seen.push(p) });
  const out = execFileSync("docker", ["-H", ENDPOINT, "images", "-q", image], { encoding: "utf8" });
  assert.ok(out.trim(), "image is present after the pull");
});

realTest("registry unreachable (connection refused): classified as offline, with Retry advice", async () => {
  // 127.0.0.1:1 refuses connections locally, so this needs no internet and no proxy.
  const err = await pullImage({ endpoint: ENDPOINT, image: "127.0.0.1:1/poseye/none:1" }).then(() => null, (e) => e);
  assert.ok(err, "pull must fail");
  assert.equal(explainEngineError(err).phase, "nodeodm_offline");
});

mockTest("offline Docker transport errors map to the offline phase, not a generic engine error", () => {
  const raw = 'failed to resolve reference "x/y:1": failed to do request: Head "https://x/v2/": Forbidden';
  assert.equal(explainEngineError(new Error(raw)).phase, "nodeodm_offline");
});

mockTest("double click: a second start while setup runs shares the first attempt and provisions once", async () => {
  let provisions = 0;
  let release;
  const setup = createEngineSetup({
    updateStatus: () => {},
    provision: () => { provisions++; return new Promise((r) => { release = r; }); },
  });
  const a = setup();
  const b = setup();
  assert.equal(a, b);
  await new Promise((r) => setTimeout(r, 5)); // provisioning starts on the next tick
  release();
  await a;
  assert.equal(provisions, 1);
});

mockTest("app closed mid-download: a new session after reopening starts a fresh pull, nothing is left running", async () => {
  const pulls = [];
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => false,
    imageLocal: async () => false,
    pullImage: async (image) => { pulls.push(image); if (pulls.length === 1) throw new Error("connection reset by peer"); },
    removeContainer: async () => {},
    createContainer: async () => {},
    waitReady: async () => {},
  };
  await assert.rejects(planNodeOdm(ops, { gpuPreferred: false }), (e) => explainEngineError(e).phase === "nodeodm_offline");
  const plan = await planNodeOdm(ops, { gpuPreferred: false });
  assert.equal(plan.action, "created");
  assert.deepEqual(pulls, [DEFAULT_CPU_IMAGE, DEFAULT_CPU_IMAGE], "retry pulls once more, never twice concurrently");
});

mockTest("network restored: a failed pull retried later succeeds without reopening the app", async () => {
  let online = false;
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => false,
    imageLocal: async () => false,
    pullImage: async () => { if (!online) throw new Error("dial tcp: lookup registry-1.docker.io: no such host"); },
    removeContainer: async () => {},
    createContainer: async () => {},
    waitReady: async () => {},
  };
  await assert.rejects(planNodeOdm(ops, { gpuPreferred: false }));
  online = true;
  assert.equal((await planNodeOdm(ops, { gpuPreferred: false })).action, "created");
});

mockTest("Docker restarts during startup: the wait keeps probing until the engine answers", async () => {
  let elapsed = 0;
  let probes = 0;
  const ok = await waitForDocker({
    probe: async () => { probes++; return probes >= 4; },
    sleep: async (ms) => { elapsed += ms; },
    now: () => elapsed,
  });
  assert.equal(ok, true);
  assert.equal(probes, 4);
});

mockTest("timeouts: an engine that never answers stops at the bound and is reported as stopped", async () => {
  let elapsed = 0;
  const ok = await waitForDocker({
    probe: async () => false,
    sleep: async (ms) => { elapsed += ms; },
    now: () => elapsed,
    timeoutMs: 30000,
  });
  assert.equal(ok, false);
  assert.ok(elapsed <= 30000);
});

mockTest("wrong image in a managed container is replaced, not reused", async () => {
  const removed = [];
  const created = [];
  const ops = {
    inspectContainer: async () => managed({ image: "opendronemap/nodeodm:0.0.1" }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async ({ image }) => { created.push(image); },
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" });
  assert.equal(plan.action, "upgraded");
  assert.deepEqual(removed, ["poseye-nodeodm"]);
  assert.deepEqual(created, [DEFAULT_CPU_IMAGE]);
});

mockTest("upgrade from 1.0: a 1.0 container without the managed label is adopted, not recreated, when it runs the pinned image", async () => {
  const removed = [];
  const ops = {
    inspectContainer: async () => managed({ labels: {} }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async () => {},
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" });
  assert.equal(plan.action, "reused");
  assert.deepEqual(removed, []);
});

mockTest("image references: a registry port is not read as the tag", () => {
  const { parseImageRef } = require("../electron/docker_startup.cjs");
  assert.deepEqual(parseImageRef("opendronemap/nodeodm:3.6.2"), { name: "opendronemap/nodeodm", tag: "3.6.2" });
  assert.deepEqual(parseImageRef("localhost:5000/poseye/engine:1"), { name: "localhost:5000/poseye/engine", tag: "1" });
  assert.deepEqual(parseImageRef("localhost:5000/poseye/engine"), { name: "localhost:5000/poseye/engine", tag: "latest" });
});

mockTest("GPU image not pullable: falls back to the CPU image with the reason recorded", async () => {
  const pulled = [];
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => true,
    imageLocal: async () => false,
    pullImage: async (image) => { pulled.push(image); if (image === DEFAULT_GPU_IMAGE) throw new Error("manifest unknown"); },
    removeContainer: async () => {},
    createContainer: async () => {},
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: true });
  assert.equal(plan.action, "fallback_cpu");
  assert.match(plan.reason, /manifest unknown/);
  assert.deepEqual(pulled, [DEFAULT_GPU_IMAGE, DEFAULT_CPU_IMAGE]);
});

mockTest("cancel before the engine is ready does not leave a container recreated behind the user", async () => {
  const removed = [];
  const ops = {
    inspectContainer: async () => managed(),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async () => {},
    waitReady: async () => { throw cancelledError(); },
  };
  await assert.rejects(provisionNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" }), { phase: "setup_cancelled" });
  assert.deepEqual(removed, []);
});

// Digest pinning (issue #16): a tag is not trusted on its own; the registry digest must be the pinned one.
const { IMAGE_DIGESTS, repoDigestsMatch } = require("../electron/nodeodm_plan.cjs");
const PINNED_DIGEST = IMAGE_DIGESTS[DEFAULT_CPU_IMAGE];
const PINNED_REPO_DIGESTS = [`opendronemap/nodeodm@${PINNED_DIGEST}`];
const WRONG_DIGEST = `sha256:${"0".repeat(64)}`;

mockTest("digest pin: an image whose registry digest is the pinned one is accepted without a pull", async () => {
  const pulled = [];
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    imageVerified: async () => true,
    pullImage: async (image) => { pulled.push(image); },
    removeContainer: async () => {},
    createContainer: async () => {},
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: false });
  assert.equal(plan.action, "created");
  assert.deepEqual(pulled, [], "a 1.0 user's existing 3.6.2 image is not downloaded again");
});

mockTest("digest pin: a running container on the pinned digest is reused and not recreated", async () => {
  const removed = [];
  const ops = {
    inspectContainer: async () => managed({ repoDigests: PINNED_REPO_DIGESTS }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    imageVerified: async () => true,
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async () => {},
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" });
  assert.equal(plan.action, "reused");
  assert.deepEqual(removed, [], "the user's container is kept");
});

mockTest("digest pin: a wrong digest under the pinned tag is not accepted; the pinned image is pulled and the container replaced", async () => {
  const pulled = [];
  const removed = [];
  let pinned = false; // the tag points at the wrong build until the pull moves it
  const ops = {
    inspectContainer: async () => managed({ repoDigests: [`opendronemap/nodeodm@${WRONG_DIGEST}`] }),
    hostGpuUsable: async () => false,
    imageLocal: async () => true,
    imageVerified: async () => pinned,
    pullImage: async (image) => { pulled.push(image); pinned = true; },
    removeContainer: async (n) => { removed.push(n); },
    createContainer: async () => {},
    waitReady: async () => {},
  };
  const plan = await planNodeOdm(ops, { gpuPreferred: false, containerName: "poseye-nodeodm" });
  assert.equal(plan.action, "upgraded");
  assert.deepEqual(pulled, [DEFAULT_CPU_IMAGE]);
  assert.deepEqual(removed, ["poseye-nodeodm"]);
});

mockTest("digest pin: a pull that lands on other content is refused, not started", async () => {
  const created = [];
  const ops = {
    inspectContainer: async () => null,
    hostGpuUsable: async () => false,
    imageLocal: async () => false,
    imageVerified: async () => false,
    pullImage: async () => {},
    removeContainer: async () => {},
    createContainer: async (c) => { created.push(c.image); },
    waitReady: async () => {},
  };
  await assert.rejects(planNodeOdm(ops, { gpuPreferred: false }), /does not match the pinned digest/);
  assert.deepEqual(created, []);
});

mockTest("digest pin: a container whose image has no registry digest (built or loaded locally) is not reused", () => {
  assert.equal(repoDigestsMatch([], DEFAULT_CPU_IMAGE), false);
  assert.equal(repoDigestsMatch(PINNED_REPO_DIGESTS, DEFAULT_CPU_IMAGE), true);
  assert.equal(repoDigestsMatch([`other/repo@${PINNED_DIGEST}`], DEFAULT_CPU_IMAGE), false);
  assert.equal(repoDigestsMatch([`registry.example.com/opendronemap/nodeodm@${PINNED_DIGEST}`], DEFAULT_CPU_IMAGE), true);
});
