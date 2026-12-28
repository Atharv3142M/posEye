import release from '../data/release.json';
import { initChrome } from '../lib/chrome.js';

initChrome();

const copyBtn = document.querySelector('#copy-build-cmds');
const cmdBlock = document.querySelector('#build-cmds');
const copyStatus = document.querySelector('#copy-status');

if (copyBtn && cmdBlock) {
  copyBtn.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(cmdBlock.textContent.trim());
      if (copyStatus) copyStatus.textContent = 'Build commands copied to clipboard.';
    } catch {
      if (copyStatus) copyStatus.textContent = 'Clipboard blocked by browser. Copy commands manually above.';
    }
  });
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return '';
  const mb = bytes / (1024 * 1024);
  return `${mb.toFixed(1)} MB`;
}

function escapeHtml(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Release text comes from the GitHub API, so every piece is escaped before any tag is added.
// https links are kept; relative links (files in the release's repository) point at that tag on GitHub.
let releaseFileBase = '';

function renderInline(text) {
  const codes = [];
  let html = escapeHtml(text).replace(/`([^`]+)`/g, (_, code) => {
    codes.push(code);
    return '\u0000' + (codes.length - 1) + '\u0000';
  });
  html = html.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, url) => {
    const href = /^https:\/\//.test(url) ? url : /^[A-Za-z0-9_./-]+$/.test(url) && releaseFileBase ? releaseFileBase + url : '';
    if (!href) return label;
    return '<a href="' + href + '" target="_blank" rel="noreferrer">' + label + '</a>';
  });
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/(^|[\s(])\*([^*\s][^*]*?)\*(?=[\s).,;:!?]|$)/g, '$1<em>$2</em>');
  return html.replace(/\u0000(\d+)\u0000/g, (_, i) => '<code>' + escapeHtml(codes[Number(i)]) + '</code>');
}

function splitTableRow(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim());
}

function renderReleaseMarkdown(bodyText) {
  if (!bodyText) return 'No changelog description provided for this release.';
  const lines = bodyText.replace(/\r/g, '').split('\n');
  const out = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trim();

    if (!line) { i++; continue; }

    if (line.startsWith('```')) {
      const code = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        code.push(lines[i]);
        i++;
      }
      i++;
      out.push('<pre class="code-block" style="font-size:12px;margin:8px 0;"><code>' + escapeHtml(code.join('\n')) + '</code></pre>');
      continue;
    }

    if (line.startsWith('|') && i + 1 < lines.length && /^\|?\s*:?-{3,}/.test(lines[i + 1].trim())) {
      const header = splitTableRow(line);
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith('|')) {
        rows.push(splitTableRow(lines[i]));
        i++;
      }
      const hasHeader = header.some((cell) => cell.length > 0);
      const cellStyle = 'padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;';
      let table = '<div style="overflow-x:auto;margin:8px 0;"><table style="width:100%;border-collapse:collapse;font-size:12px;">';
      if (hasHeader) {
        table += '<thead><tr>' + header.map((c) => '<th style="' + cellStyle + 'color:var(--ink);">' + renderInline(c) + '</th>').join('') + '</tr></thead>';
      }
      table += '<tbody>' + rows.map((r) => '<tr>' + r.map((c) => '<td style="' + cellStyle + '">' + renderInline(c) + '</td>').join('') + '</tr>').join('') + '</tbody></table></div>';
      out.push(table);
      continue;
    }

    if (line.startsWith('>')) {
      const quote = [];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quote.push(lines[i].trim().replace(/^>\s?/, ''));
        i++;
      }
      const body = quote
        .filter((q) => q.length > 0)
        .map((q) => {
          const marker = q.match(/^\[!(\w+)\]$/);
          if (marker) return '<strong>' + marker[1].charAt(0) + marker[1].slice(1).toLowerCase() + ':</strong>';
          return renderInline(q);
        })
        .join('<br>');
      out.push('<blockquote style="margin:10px 0;padding:8px 12px;border-left:3px solid var(--accent);color:var(--ink);">' + body + '</blockquote>');
      continue;
    }

    if (line.startsWith('### ')) {
      out.push('<h4 style="margin:14px 0 6px;color:var(--ink);">' + renderInline(line.slice(4)) + '</h4>');
      i++;
      continue;
    }
    if (line.startsWith('## ')) {
      out.push('<h4 style="margin:16px 0 8px;color:var(--accent);">' + renderInline(line.slice(3)) + '</h4>');
      i++;
      continue;
    }
    if (line.startsWith('# ')) {
      out.push('<h4 style="margin:16px 0 8px;color:var(--accent);">' + renderInline(line.slice(2)) + '</h4>');
      i++;
      continue;
    }

    if (line.startsWith('- ') || line.startsWith('* ')) {
      const items = [];
      while (i < lines.length && /^\s*[-*] /.test(lines[i])) {
        items.push('<li>' + renderInline(lines[i].trim().slice(2)) + '</li>');
        i++;
      }
      out.push('<ul style="margin:6px 0;padding-left:18px;">' + items.join('') + '</ul>');
      continue;
    }

    out.push('<p style="margin:6px 0;">' + renderInline(line) + '</p>');
    i++;
  }

  return out.join('');
}

const RELEASES_URL = 'https://api.github.com/repos/Atharv3142M/posEye/releases?per_page=10';
const RELEASES_CACHE_KEY = 'posEye.releases.v1';
const RELEASES_TTL_MS = 15 * 60 * 1000;

// Reuse the last answer for 15 minutes and give up after 8 seconds, so a slow or rate-limited
// GitHub API does not hold the page. Unauthenticated calls are limited per hour.
async function fetchReleases() {
  try {
    const cached = JSON.parse(sessionStorage.getItem(RELEASES_CACHE_KEY) || 'null');
    if (cached && Date.now() - cached.at < RELEASES_TTL_MS) return cached.data;
  } catch {
    // Storage unavailable: fall through to a normal fetch.
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(RELEASES_URL, { signal: controller.signal });
    if (!res.ok) throw new Error(`GitHub API HTTP ${res.status}`);
    const data = await res.json();
    try {
      sessionStorage.setItem(RELEASES_CACHE_KEY, JSON.stringify({ at: Date.now(), data }));
    } catch {
      // Quota exceeded or storage blocked: the page still works without the cache.
    }
    return data;
  } finally {
    clearTimeout(timer);
  }
}

// Render one release into the download card. The same code path serves the build-time snapshot
// and a newer release found in the browser.
function applyRelease(data) {
  const badgeEl = document.querySelector('#release-badge');
  const titleEl = document.querySelector('#release-title');
  const tagEl = document.querySelector('#release-tag');
  const dateEl = document.querySelector('#release-date');
  const btnExe = document.querySelector('#btn-download-exe');
  const btnAll = document.querySelector('#btn-download-all');
  const downloadsContainer = document.querySelector('#release-downloads');
  const notesContent = document.querySelector('#release-notes-content');
  const smartNote = document.querySelector('#smartscreen-note');

  if (titleEl) titleEl.textContent = data.name || data.tag_name || 'posEye Release';
  if (tagEl) tagEl.textContent = data.tag_name || 'Latest';
  if (badgeEl) badgeEl.textContent = data.prerelease ? 'Pre-release' : 'Release';

  if (dateEl && data.published_at) {
    const pubDate = new Date(data.published_at).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
    dateEl.textContent = `Published on ${pubDate} via GitHub Releases`;
  }

  if (btnAll && data.html_url) btnAll.href = data.html_url;
  releaseFileBase = data.tag_name ? `https://github.com/Atharv3142M/posEye/blob/${data.tag_name}/` : '';
  const exeAsset = (data.assets || []).find((a) => a.name.endsWith('.exe'));
  const zipAsset = (data.assets || []).find((a) => a.name.endsWith('.zip'));
  if (exeAsset && btnExe) {
    btnExe.href = exeAsset.browser_download_url;
    const sizeStr = formatBytes(exeAsset.size);
    btnExe.textContent = `Download ${exeAsset.name}${sizeStr ? ` (${sizeStr})` : ''}`;
  }
  let zipBtn = document.querySelector('#btn-download-zip');
  if (zipAsset && downloadsContainer) {
    if (!zipBtn) {
      zipBtn = document.createElement('a');
      zipBtn.id = 'btn-download-zip';
      zipBtn.className = 'button quiet';
      zipBtn.target = '_blank';
      zipBtn.rel = 'noreferrer';
      downloadsContainer.appendChild(zipBtn);
    }
    zipBtn.href = zipAsset.browser_download_url;
    const zipSize = formatBytes(zipAsset.size);
    zipBtn.textContent = `Download Portable ${zipAsset.name}${zipSize ? ` (${zipSize})` : ''}`;
  } else if (zipBtn) {
    zipBtn.remove();
  }

  if (notesContent && data.body) notesContent.innerHTML = renderReleaseMarkdown(data.body);

  // The Smart App Control note is shown only for a 1.0.0 or later release, so it never appears before that ships.
  if (smartNote) smartNote.hidden = !isOneOrLater(data.tag_name);
}

function isOneOrLater(tag) {
  const major = parseInt(String(tag || '').replace(/^v/, ''), 10);
  return Number.isFinite(major) && major >= 1;
}

// The snapshot is written at build time (scripts/fetch-release.mjs) and rendered before the page is shown.
const snapshot = release;

applyRelease(snapshot);

// Check GitHub once per visit. Update only when a release is newer than the snapshot. A failed check
// leaves the snapshot in place, which is what the page showed already.
async function checkForNewerRelease() {
  try {
    const releases = await fetchReleases();
    const latest = releases.find((r) => !r.draft);
    if (!latest || latest.tag_name === snapshot.tag_name) return;
    if (!snapshot.published_at || new Date(latest.published_at) <= new Date(snapshot.published_at)) return;
    applyRelease({
      tag_name: latest.tag_name,
      name: latest.name || latest.tag_name,
      published_at: latest.published_at,
      html_url: latest.html_url,
      prerelease: !!latest.prerelease,
      body: latest.body || '',
      assets: (latest.assets || []).map((a) => ({ name: a.name, size: a.size, browser_download_url: a.browser_download_url })),
    });
  } catch (err) {
    console.warn('[posEye Releases] could not check for a newer release; showing the build-time snapshot:', err);
  }
}

checkForNewerRelease();
