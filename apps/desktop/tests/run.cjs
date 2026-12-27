const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");

const testsDir = __dirname;
const files = fs
  .readdirSync(testsDir)
  .filter((f) => f.endsWith(".test.cjs"))
  .map((f) => path.join(testsDir, f));

// Electron 42+ unpacks its binary on first use. Test files run in parallel, so unpack once here:
// launching electron.exe while another file is still writing it fails on Windows.
const install = spawnSync(process.execPath, [require.resolve("electron/install.js")], { stdio: "inherit" });
if (install.status !== 0) process.exit(install.status ?? 1);

const res = spawnSync(process.execPath, ["--test", ...files], { stdio: "inherit" });
process.exit(res.status ?? 1);
