// Build-time snapshot of the latest posEye release, written to src/data/release.json.
// The download page renders this immediately, so it does not wait on the GitHub API. The browser
// still checks GitHub on each visit and updates the page only when a newer release exists.
// If GitHub cannot be reached, the committed snapshot is kept and the build still succeeds.
import { writeFile, readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const OUT = fileURLToPath(new URL('../src/data/release.json', import.meta.url));
const URL_RELEASES = 'https://api.github.com/repos/Atharv3142M/posEye/releases?per_page=10';

function pick(r) {
  return {
    tag_name: r.tag_name,
    name: r.name || r.tag_name,
    published_at: r.published_at,
    html_url: r.html_url,
    prerelease: !!r.prerelease,
    body: r.body || '',
    assets: (r.assets || []).map((a) => ({ name: a.name, size: a.size, browser_download_url: a.browser_download_url })),
  };
}

try {
  const headers = { accept: 'application/vnd.github+json' };
  if (process.env.GITHUB_TOKEN) headers.authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  const res = await fetch(URL_RELEASES, { headers, signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const list = await res.json();
  const latest = list.find((r) => !r.draft);
  if (!latest) throw new Error('no published release');
  await writeFile(OUT, JSON.stringify(pick(latest), null, 2) + '\n');
  console.log(`release.json: ${latest.tag_name}`);
} catch (err) {
  let kept = 'none';
  try {
    kept = JSON.parse(await readFile(OUT, 'utf8')).tag_name;
  } catch {
    // No committed snapshot either.
  }
  console.warn(`release.json: kept the committed snapshot (${kept}); GitHub was not reachable: ${err.message}`);
}
