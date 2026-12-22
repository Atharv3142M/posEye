const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const os = require("node:os");
const { validateSender, jobFramesDir } = require("../electron/main.cjs");

test("validateSender - Packaged Mode", () => {
  const dummyMainFrame = { url: "poseye://app/index.html" };
  const validEvent = {
    sender: { id: 1 },
    senderFrame: dummyMainFrame,
  };

  // Valid sender from primary mainFrame with poseye://app
  assert.equal(
    validateSender(validEvent, {
      targetWebContentsId: 1,
      targetMainFrame: dummyMainFrame,
      isPackaged: true,
    }),
    true,
    "Should accept valid packaged mainFrame"
  );

  // Subpath on poseye://app
  const subpathFrame = { url: "poseye://app/projects/job-abc" };
  assert.equal(
    validateSender({ sender: { id: 1 }, senderFrame: subpathFrame }, {
      targetWebContentsId: 1,
      targetMainFrame: subpathFrame,
      isPackaged: true,
    }),
    true,
    "Should accept subpath on poseye://app"
  );

  // Reject foreign sender ID
  assert.equal(
    validateSender(validEvent, {
      targetWebContentsId: 99,
      targetMainFrame: dummyMainFrame,
      isPackaged: true,
    }),
    false,
    "Should reject non-matching webContents ID"
  );

  // Reject subframe / iframe
  const subframe = { url: "poseye://app/index.html" };
  assert.equal(
    validateSender({ sender: { id: 1 }, senderFrame: subframe }, {
      targetWebContentsId: 1,
      targetMainFrame: dummyMainFrame,
      isPackaged: true,
    }),
    false,
    "Should reject child subframe"
  );

  // Reject untrusted web origins in packaged mode
  const maliciousOrigins = [
    "http://malicious.com",
    "https://evil.attacker.com/page.html",
    "http://localhost:3000",
    "http://127.0.0.1:5173", // dev server origin is rejected when packaged
    "file:///C:/malicious.html",
    "data:text/html,<html></html>",
    "about:blank",
  ];

  for (const url of maliciousOrigins) {
    const maliciousFrame = { url };
    assert.equal(
      validateSender({ sender: { id: 1 }, senderFrame: maliciousFrame }, {
        targetWebContentsId: 1,
        targetMainFrame: maliciousFrame,
        isPackaged: true,
      }),
      false,
      `Should reject untrusted URL in packaged mode: ${url}`
    );
  }
});

test("validateSender - Development Mode", () => {
  const devFrame = { url: "http://127.0.0.1:5173/index.html" };
  const localhostFrame = { url: "http://localhost:5173/projects" };
  const appFrame = { url: "poseye://app/index.html" };

  // Accept 127.0.0.1:5173
  assert.equal(
    validateSender({ sender: { id: 1 }, senderFrame: devFrame }, {
      targetWebContentsId: 1,
      targetMainFrame: devFrame,
      isPackaged: false,
    }),
    true,
    "Should accept dev origin 127.0.0.1:5173"
  );

  // Accept localhost:5173
  assert.equal(
    validateSender({ sender: { id: 1 }, senderFrame: localhostFrame }, {
      targetWebContentsId: 1,
      targetMainFrame: localhostFrame,
      isPackaged: false,
    }),
    true,
    "Should accept dev origin localhost:5173"
  );

  // Accept poseye://app in dev
  assert.equal(
    validateSender({ sender: { id: 1 }, senderFrame: appFrame }, {
      targetWebContentsId: 1,
      targetMainFrame: appFrame,
      isPackaged: false,
    }),
    true,
    "Should accept poseye://app in dev"
  );

  // Reject foreign origins in dev
  const untrustedDevOrigins = [
    "http://127.0.0.1:3000",
    "http://127.0.0.1:8765",
    "http://evil.com",
    "https://phishing.site",
  ];

  for (const url of untrustedDevOrigins) {
    const badFrame = { url };
    assert.equal(
      validateSender({ sender: { id: 1 }, senderFrame: badFrame }, {
        targetWebContentsId: 1,
        targetMainFrame: badFrame,
        isPackaged: false,
      }),
      false,
      `Should reject untrusted URL in dev mode: ${url}`
    );
  }
});

test("jobFramesDir - only plain job ids map into the jobs folder", () => {
  const jobsDir = path.join(os.tmpdir(), "jobs");
  assert.equal(jobFramesDir(jobsDir, "0123456789ab"), path.join(jobsDir, "0123456789ab", "extract", "frames"));
  for (const bad of ["../../etc", "0123456789AB", "0123456789a", "0123456789abc", "", null, 42, "..\\x"]) {
    assert.equal(jobFramesDir(jobsDir, bad), null, `should reject ${String(bad)}`);
  }
});
