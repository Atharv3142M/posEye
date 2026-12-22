const test = require("node:test");
const assert = require("node:assert/strict");
const { waitForDocker, createEngineSetup } = require("../electron/docker_startup.cjs");

test("cold startup waits past the old 90s cutoff, then provisions once", async () => {
  let elapsed = 0;
  let provisions = 0;
  const phases = [];
  const setup = createEngineSetup({
    updateStatus: (phase) => phases.push(phase),
    provision: async () => {
      assert.equal(await waitForDocker({
        probe: async () => elapsed >= 110000,
        sleep: async (ms) => { elapsed += ms; },
        now: () => elapsed,
      }), true);
      ++provisions;
    },
  });
  const initial = setup();
  assert.equal(setup(), initial);
  assert.deepEqual(await initial, { ok: true });
  assert.equal(provisions, 1);
  assert.deepEqual(phases, ["setup_checking", "ready"]);
});

test("the wait is bounded, including per-command time budget", async () => {
  let elapsed = 0;
  const budgets = [];
  assert.equal(await waitForDocker({
    probe: async (budget) => { budgets.push(budget); elapsed += budget; return false; },
    sleep: async (ms) => { elapsed += ms; },
    now: () => elapsed,
    timeoutMs: 15000,
  }), false);
  assert.equal(elapsed, 15000);
  assert.deepEqual(budgets, [8000, 4000]);
});

test("a failed pull can retry in the same app and preserve actionable failure phases", async () => {
  const phases = [];
  let attempts = 0;
  const setup = createEngineSetup({
    updateStatus: (phase) => phases.push(phase),
    provision: async () => {
      if (++attempts === 1) throw Object.assign(new Error("Docker still starting"), { phase: "docker_stopped" });
      if (attempts === 2) throw new Error("Image download failed");
    },
  });
  assert.deepEqual(await setup(), { ok: false, error: "Docker still starting" });
  assert.deepEqual(await setup(), { ok: false, error: "Image download failed" });
  assert.deepEqual(await setup(), { ok: true });
  assert.deepEqual(phases, ["setup_checking", "docker_stopped", "setup_checking", "nodeodm_offline", "setup_checking", "ready"]);
});
