// electron-builder afterPack hook: give every file and folder of the packed app one fixed
// modification time. The NSIS installer stores each file's time, so build-time times made two
// builds of one commit differ. The time is SOURCE_DATE_EPOCH, or the commit time for local builds.
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

function fixedTime() {
  const fromEnv = process.env.SOURCE_DATE_EPOCH;
  if (fromEnv && /^\d+$/.test(fromEnv)) return Number(fromEnv);
  return Number(execFileSync("git", ["log", "-1", "--format=%ct"], { cwd: __dirname, encoding: "utf8" }).trim());
}

function walk(dir, visit) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, visit);
    visit(full);
  }
}

exports.default = async function normalizeTimestamps(context) {
  const seconds = fixedTime();
  let count = 0;
  walk(context.appOutDir, (entry) => {
    fs.utimesSync(entry, seconds, seconds);
    count += 1;
  });
  fs.utimesSync(context.appOutDir, seconds, seconds);
  console.log(`normalize-timestamps: set ${count} entries to ${seconds}`);
};
