// Writes src/release.json from GitHub's latest stable release. `--check` only compares, and fails when the file is out of date.
// Run it after every stable release: npm run release:update
import { readFileSync, writeFileSync } from 'node:fs';

const file = new URL('../src/release.json', import.meta.url);
const token = process.env.GITHUB_TOKEN || process.env.GH_TOKEN;
const res = await fetch('https://api.github.com/repos/Atharv3142M/posEye/releases/latest', { headers: token ? { authorization: `Bearer ${token}` } : {} });
if (!res.ok) throw new Error(`GitHub API HTTP ${res.status}`);
const release = await res.json();
const installer = release.assets.find((a) => a.name.endsWith('.exe'));
if (!installer?.digest?.startsWith('sha256:')) throw new Error(`${release.tag_name} has no installer with a SHA-256 digest`);

const next = `${JSON.stringify({
  tag: release.tag_name,
  version: release.tag_name.replace(/^v/, ''),
  date: release.published_at.slice(0, 10),
  installer: installer.name,
  size: `${(installer.size / 1048576).toFixed(1)} MB`,
  sha256: installer.digest.slice(7),
}, null, 2)}\n`;

if (process.argv.includes('--check')) {
  if (next !== readFileSync(file, 'utf8')) throw new Error(`src/release.json is out of date: the latest stable release is ${release.tag_name}`);
  console.log(`src/release.json matches ${release.tag_name}`);
} else {
  writeFileSync(file, next);
  console.log(`src/release.json now describes ${release.tag_name}`);
}
