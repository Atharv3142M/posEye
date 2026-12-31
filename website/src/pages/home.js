import { initChrome } from '../lib/chrome.js';

initChrome();

// Without this script the two pictures simply sit one above the other.
const compare = document.querySelector('#compare-slider');
const range = compare?.querySelector('input');
if (range) {
  const update = () => {
    compare.style.setProperty('--cut', `${range.value}%`);
    range.setAttribute('aria-valuetext', `${range.value}% original frame, ${100 - range.value}% reconstruction`);
  };
  compare.classList.add('is-live');
  range.hidden = false;
  range.addEventListener('input', update);
  update();
}

// Without this script the link opens the film file itself.
const player = document.querySelector('#film-player');
const fullLink = document.querySelector('#film-full');
const status = document.querySelector('#film-status');
if (player && fullLink) {
  const source = player.querySelector('source');
  // A missing or blocked file reports on <source> first, and on the player once it has a src of its own.
  const failed = () => {
    status.textContent = 'The video could not be loaded. Check your connection, or use the link to open the file.';
  };
  source.addEventListener('error', failed);
  player.addEventListener('error', failed);
  player.addEventListener('playing', () => { status.textContent = ''; });

  fullLink.addEventListener('click', (event) => {
    event.preventDefault();
    const track = document.createElement('track');
    Object.assign(track, { kind: 'captions', srclang: 'en', label: 'English', src: fullLink.dataset.captions, default: true });
    player.append(track);
    player.src = fullLink.href;
    player.setAttribute('aria-label', 'posEye film, Beyond the Frame, 2 minutes');
    const file = document.querySelector('#film-file');
    file.href = fullLink.href;
    file.textContent = 'Open the full film as a file (36 MB)';
    fullLink.hidden = true;
    player.focus();
    player.play().catch(() => {}); // The controls stay available if the browser refuses to start it.
  });
}
