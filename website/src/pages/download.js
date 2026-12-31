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

function escapeHtml(text) {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Release text comes from the GitHub API, so every piece is escaped before any tag is added.
// Links inside the repository are written relative to Docs/, where the notes live; other schemes stay plain text.
const DOCS_URL = 'https://github.com/Atharv3142M/posEye/blob/main/Docs/';

function renderInline(text) {
  const codes = [];
  let html = escapeHtml(text).replace(/`([^`]+)`/g, (_, code) => {
    codes.push(code);
    return '\u0000' + (codes.length - 1) + '\u0000';
  });
  html = html.replace(/\[([^\]]+)\]\((https:\/\/[^)\s]+|[\w./#-]+)\)/g, (_, label, url) =>
    '<a href="' + new URL(url, DOCS_URL).href + '" target="_blank" rel="noreferrer">' + label + '</a>');
  html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  return html.replace(/\u0000(\d+)\u0000/g, (_, i) => '<code>' + escapeHtml(codes[Number(i)]) + '</code>');
}

function splitTableRow(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim());
}

function renderReleaseMarkdown(bodyText) {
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
// GitHub API does not hold the download card in its loading state. Unauthenticated calls are limited per hour.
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

// The page already describes the stable release it was built with. This adds the notes, and moves the page on if a newer stable release exists.
async function showLatestStable() {
  const release = (await fetchReleases()).find((r) => !r.draft && !r.prerelease);
  const exe = release?.assets.find((a) => a.name.endsWith('.exe'));
  const sha = exe?.digest?.replace('sha256:', '');
  if (!sha) return;

  const set = (id, text) => { document.querySelector(id).textContent = text; };
  set('#release-title', `posEye ${release.tag_name.replace(/^v/, '')}`);
  set('#release-date', release.published_at.slice(0, 10));
  set('#btn-download-exe', `Download ${exe.name} (${(exe.size / 1048576).toFixed(1)} MB)`);
  set('#verify-cmd', `Get-FileHash .\\${exe.name} -Algorithm SHA256`);
  set('#release-sha', sha);
  document.querySelector('#btn-download-exe').href = exe.browser_download_url;
  document.querySelector('#btn-download-all').href = release.html_url;

  if (release.body) {
    document.querySelector('#release-notes-content').innerHTML = renderReleaseMarkdown(release.body);
    document.querySelector('#release-notes').hidden = false;
  }
}

showLatestStable().catch((err) => console.warn('[posEye] Could not reach GitHub, showing the release this page was built with.', err));
