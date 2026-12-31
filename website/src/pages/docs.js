import { initChrome } from '../lib/chrome.js';

initChrome();

const search = document.querySelector('#doc-search');
const items = document.querySelectorAll('.faq-item');
const buttons = document.querySelectorAll('[data-cat][aria-pressed]');
const empty = document.querySelector('#faq-empty');
let category = 'all';

function filter() {
  const query = search.value.trim().toLowerCase();
  let shown = 0;
  items.forEach((item) => {
    const match = (category === 'all' || item.dataset.cat === category) && item.textContent.toLowerCase().includes(query);
    item.hidden = !match;
    if (match) shown += 1;
  });
  empty.hidden = shown > 0;
}

buttons.forEach((button) => {
  button.addEventListener('click', () => {
    category = button.dataset.cat;
    buttons.forEach((b) => b.setAttribute('aria-pressed', String(b === button)));
    filter();
  });
});
search.addEventListener('input', filter);
