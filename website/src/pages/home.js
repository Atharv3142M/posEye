import { initChrome, reducedMotion } from '../lib/chrome.js';

initChrome();

const story = document.querySelector('.story');
const stage = story?.querySelector('.story-stage');
const canvas = story?.querySelector('.story-canvas');
const chapters = story?.querySelector('.chapters');

// Enhanced scroll scene only on wide, mouse-driven screens; touch and narrow layouts keep the static plates.
const wide = window.matchMedia('(min-width: 1024px) and (hover: hover) and (pointer: fine)');
const disabled = new URLSearchParams(window.location.search).has('static');

function webglAvailable() {
  try {
    const c = document.createElement('canvas');
    return Boolean(window.WebGLRenderingContext && (c.getContext('webgl2') || c.getContext('webgl')));
  } catch {
    return false;
  }
}

const root = document.documentElement;
let running = null;
let starting = false;

async function enhance() {
  if (running || starting || !wide.matches) return;
  starting = true;
  root.classList.add('js-scene');
  try {
    const { startStory } = await import('../lib/home-story.js');
    if (wide.matches) running = await startStory({ story, stage, canvas, chapters });
    else root.classList.remove('js-scene');
  } catch (err) {
    console.warn('[posEye] Scroll scene unavailable, keeping the poster.', err);
    story.classList.remove('has-scene');
    root.classList.remove('js-scene');
  } finally {
    starting = false;
  }
}

function teardown() {
  running?.destroy();
  running = null;
  story.classList.remove('has-scene');
  root.classList.remove('js-scene');
}

if (story && stage && canvas && chapters && !reducedMotion && !disabled && webglAvailable()) {
  // The poster is the LCP; fetch the 3D payload only after load, when the browser is idle.
  const kick = () => (window.requestIdleCallback ? window.requestIdleCallback(enhance, { timeout: 1500 }) : setTimeout(enhance, 200));
  if (document.readyState === 'complete') kick();
  else window.addEventListener('load', kick, { once: true });

  wide.addEventListener('change', (e) => (e.matches ? enhance() : teardown()));
  // Turning on reduced motion mid-visit swaps the flight for the static stills straight away.
  window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', (e) => (e.matches ? teardown() : enhance()));
} else {
  root.classList.remove('js-scene');
}
