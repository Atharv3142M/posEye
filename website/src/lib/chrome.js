// Shared site chrome. Deliberately free of GSAP, Lenis and Three.js so every route renders without them;
// pages that need motion or WebGL import those themselves.
export const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export function initTheme() {
  const STORAGE_KEY = 'poseye-theme';
  const getPreferred = () => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === 'dark' || saved === 'light') return saved;
    } catch {
      // ignore storage access restrictions
    }
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  };

  const applyTheme = (theme) => {
    document.documentElement.setAttribute('data-theme', theme);
    document.querySelectorAll('.theme-toggle').forEach((btn) => {
      btn.setAttribute('aria-pressed', String(theme === 'dark'));
      const label = `Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`;
      btn.setAttribute('title', label);
      btn.setAttribute('aria-label', label);
    });
  };

  applyTheme(getPreferred());

  document.querySelectorAll('.theme-toggle').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      try {
        localStorage.setItem(STORAGE_KEY, next);
      } catch {}
      applyTheme(next);
      window.dispatchEvent(new CustomEvent('themechange', { detail: { theme: next } }));
    });
  });

  try {
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
      if (!localStorage.getItem(STORAGE_KEY)) applyTheme(e.matches ? 'dark' : 'light');
    });
  } catch {}
}

export function initChrome() {
  initTheme();
  const yearEl = document.querySelector('#year');
  if (yearEl) yearEl.textContent = String(new Date().getFullYear());

  const menuBtn = document.querySelector('.menu-btn');
  const nav = document.querySelector('.navlinks');

  if (menuBtn && nav) {
    const closeMenu = (returnFocus = false) => {
      nav.classList.remove('open');
      menuBtn.setAttribute('aria-expanded', 'false');
      menuBtn.textContent = 'Menu';
      if (returnFocus) menuBtn.focus();
    };

    menuBtn.addEventListener('click', () => {
      const open = nav.classList.toggle('open');
      menuBtn.setAttribute('aria-expanded', String(open));
      menuBtn.textContent = open ? 'Close' : 'Menu';
    });

    nav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => closeMenu(false));
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && nav.classList.contains('open')) closeMenu(true);
    });

    document.addEventListener('click', (e) => {
      if (nav.classList.contains('open') && !nav.contains(e.target) && !menuBtn.contains(e.target)) {
        closeMenu(false);
      }
    });
  }
}
