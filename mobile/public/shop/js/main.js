import { mount } from './dc.js';
import { App } from './app.js';

// Loads products, site content and settings from the API. If the API isn't set up yet
// (for example on a plain static preview), it falls back to the files in /data.
async function load(apiPath, fallback) {
  try {
    const r = await fetch(apiPath, { credentials: 'same-origin' });
    if (r.ok) return await r.json();
  } catch (e) {}
  const r = await fetch(fallback);
  return r.json();
}

// Posters: block right-click / long-press "Save image" and dragging. (Screenshots can't be blocked by any website;
// the site only ever has web-size poster images, never the print files.)
const isPoster = (t) => t && t.tagName === 'IMG' && (t.getAttribute('src') || '').includes('/shop/img/posters/');
document.addEventListener('contextmenu', (e) => { if (isPoster(e.target)) e.preventDefault(); });
document.addEventListener('dragstart', (e) => { if (isPoster(e.target)) e.preventDefault(); });

Promise.all([
  load('/shop/api/products', '/shop/data/products.json'),
  load('/shop/api/content', '/shop/data/content.json'),
  load('/shop/api/config', '/shop/data/config.json')
]).then(([products, content, config]) => {
  const root = document.getElementById('app');
  root.innerHTML = '';
  mount(document.getElementById('app-tpl'), App, root, { products: products.products || products, content, config });
}).catch((e) => {
  document.getElementById('app').innerHTML = '<p style="padding:40px;font-family:Georgia,serif">Sorry, the shop could not load. Please refresh the page.</p>';
  console.error(e);
});
