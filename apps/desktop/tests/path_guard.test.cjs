const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { isInside } = require("../electron/path_guard.cjs");
const { registerIpcHandlers } = require("../electron/ipc.cjs");

const root = path.resolve("/srv/app/dist");

test("isInside - nested paths are inside, the root itself and siblings are not", () => {
  assert.equal(isInside(root, path.join(root, "assets", "a.js")), true);
  assert.equal(isInside(root, path.join(root, "index.html")), true);
  assert.equal(isInside(root, root), false);
  assert.equal(isInside(root, path.join(root, "..", "dist2", "a.js")), false);
  assert.equal(isInside(root, path.join(root, "..", "secret.txt")), false);
  assert.equal(isInside(root, path.resolve("/etc/passwd")), false);
});

test("registerIpcHandlers - registers the same channels in the same order, and refuses untrusted senders", async () => {
  const registered = [];
  const ipcMain = { handle: (channel, fn) => registered.push([channel, fn]) };
  let dialogCalls = 0;
  const dialog = { showOpenDialog: async () => { dialogCalls += 1; return { canceled: true, filePaths: [] }; } };
  registerIpcHandlers({
    ipcMain, dialog, shell: {}, app: { getPath: () => "/tmp" }, getMainWindow: () => null,
    isTrustedSender: () => false, grantImports: async () => ({ ok: true }), log: () => {},
    openExternalSafely: () => {}, readPrefs: () => ({ gpu: true }), writePrefs: () => ({}),
    appLog: [], getStartupStatus: () => null, isApiReadyForSetup: () => false,
    setupEngine: Object.assign(() => ({}), { cancel: () => {} }), initializeServices: () => ({}),
    saveStream: async () => {}, API_BASE: "http://127.0.0.1:8765", API_TOKEN: "t",
  });
  assert.deepEqual(registered.map(([channel]) => channel), [
    "dialog:video", "grant:paths", "licences:read", "dialog:srt", "dialog:gcp", "open:job-frames",
    "prefs:get", "prefs:set", "asset:save", "open:external", "get:logs", "get:status",
    "retry:engine-setup", "cancel:engine-setup",
  ]);
  const handler = Object.fromEntries(registered)["dialog:video"];
  assert.equal(await handler({}), null);
  assert.equal(dialogCalls, 0, "an untrusted sender must not open a dialog");
});
