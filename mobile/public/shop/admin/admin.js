// BloomPrint shop admin portal: orders, Zelle payments, shipping labels, products, partners, site content,
// customers and points, and shop settings. Talks to /api/admin/*.
// Every page has its own address (#/orders, #/makers/12), so refresh and the Back button work.
import { esc, usd, dollarsToCents, short, today, when, whenIn, dayOf, daysAway, toDate, toast, run, chips } from './util.js';
import { LISTS, TAB_KINDS, partnerView, openEntry, entryLink, setFilter, todoList, todoRow, bindTodos, partnerEvents, pipeline, words } from './partners.js';

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
const STATUS = { awaiting_payment: 'Awaiting payment', paid: 'Paid · to ship', shipped: 'Shipped', ready_for_pickup: 'Ready for pickup', completed: 'Completed', cancelled: 'Cancelled', expired: 'Expired' };
const PSTATUS = { active: 'For sale', sold_out: 'Sold out', coming_soon: 'Coming soon', hidden: 'Hidden' };
const CATS = ['tees', 'hoodies', 'hats', 'denim', 'accessories'];
const PAGES = [
  ['', [['home', 'Home']]],
  ['Shop', [['orders', 'Orders'], ['payments', 'Payments'], ['products', 'Products'], ['customers', 'Customers']]],
  ['Partners', [['stockists', 'Stockists'], ['makers', 'Manufacturers'], ['people', 'Models & Influencers']]],
  ['Website', [['content', 'Diary & community'], ['settings', 'Settings']]]
];
const TITLES = Object.fromEntries(PAGES.flatMap(([, list]) => list));

async function api(path, body, method) {
  const opts = { method: method || (body !== undefined ? 'POST' : 'GET'), credentials: 'same-origin', headers: {} };
  if (body instanceof Blob) { opts.body = body; opts.headers['content-type'] = body.type; }
  else if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers['content-type'] = 'application/json'; }
  const r = await fetch('/shop/api/admin' + path, opts);
  let j = {}; try { j = await r.json(); } catch (e) {}
  if (r.status === 401 && path !== '/login') { state.authed = false; render(); }
  if (!r.ok) throw new Error(j.error || 'Request failed (' + r.status + ')');
  return j;
}

const state = { authed: null, tab: 'home', entry: '', hash: '', dirty: false, summary: null, partners: [], events: [], feed: 'all', orders: [], oFilter: 'open', oQuery: '', open: null, rates: {}, payments: [], products: [], pFilter: '', pQuery: '', editing: null, content: [], customers: [], cQuery: '', settings: null, notify: [] };
const app = $('#app');
const reload = () => { state.dirty = false; return load(); };
const ctx = { state, api, reload, render: () => render(), reopen: () => { openFromAddress(); render(); } };

// When you were last here, so Home can mark what is new since then. A break of 30 minutes counts as a new visit.
let lastVisit = 0;
try {
  const v = JSON.parse(localStorage.getItem('wad:admin:visit') || '{}'); const now = Date.now();
  lastVisit = now - (v.at || 0) > 1800000 ? v.at || 0 : v.prev || 0;
  const mark = () => localStorage.setItem('wad:admin:visit', JSON.stringify({ prev: lastVisit, at: Date.now() }));
  mark(); setInterval(() => { if (!document.hidden) try { mark(); } catch (e) {} }, 60000);
} catch (e) {}

// The admin is at /shop/admin/ (the folder's index.html).

// ---------------- shell ----------------
async function boot() {
  try { state.summary = await api('/summary'); state.authed = true; } catch (e) { state.authed = false; }
  if (state.authed) route(); else render();
}
function route() {
  if (!state.authed) return;
  if (state.dirty && location.hash !== state.hash && !confirm('Leave without saving your changes?')) { history.pushState(null, '', state.hash || '#/home'); return; }
  const [tab, ...rest] = location.hash.replace(/^#\/?/, '').split('/');
  state.dirty = false; state.detailsOpen = false; state.hash = location.hash; state.tab = TITLES[tab] ? tab : 'home';
  try { state.entry = decodeURIComponent(rest.join('/')); } catch (e) { state.entry = ''; }
  if (state.tab === 'orders' && state.entry) { state.open = state.entry; state.oFilter = 'all'; state.oQuery = state.entry; }
  if (state.tab === 'customers' && state.entry) state.cQuery = state.entry;
  document.body.classList.remove('menu');
  openFromAddress(); render(); window.scrollTo(0, 0); load();
}
// Opens the entry or product named in the address, if there is one.
function openFromAddress() {
  const kind = TAB_KINDS[state.tab]; const id = state.entry;
  state.partner = kind && id ? openEntry(kind, id, state.partners) : null;
  state.editing = null;
  if (state.tab === 'products' && id) {
    const p = state.products.find((x) => x.key === id);
    state.editing = id === 'new' ? { isNew: true, key: '', name: '', price_cents: 0, status: 'hidden', cat: 'tees', fit: 'over', swap: false, sizes: ['S', 'M', 'L', 'XL'], sold_sizes: [], eyebrow: 'BloomPrint', desc: [], details: [], imgs: [], weight_oz: 10, sort: state.products.length } : p ? structuredClone(p) : null;
  }
}
const todoDue = (kind) => todoList(state.partners).filter((t) => (!kind || t.p.kind === kind) && t.due && daysAway(t.due) <= 0).length;
function render() {
  if (!state.authed) return renderLogin();
  if (!$('#main')) renderShell();
  const s = state.summary || {}; const kinds = { stockists: 'stockist', makers: 'maker', people: 'person' };
  const badge = (k) => (k === 'orders' ? s.to_ship : k === 'payments' ? s.unmatched : kinds[k] ? todoDue(kinds[k]) : 0) || 0;
  $('#nav').innerHTML = PAGES.map(([group, list]) => `${group ? `<h4>${group}</h4>` : ''}${list.map(([k, l]) => `<a href="#/${k}" ${state.tab === k ? 'class="on" aria-current="page"' : ''}>${esc(l)}${badge(k) ? `<span class="badge" title="Needs attention">${badge(k)}</span>` : ''}</a>`).join('')}`).join('');
  const waiting = (s.to_ship || 0) + (s.unmatched || 0) + todoDue();
  document.title = (waiting ? `(${waiting}) ` : '') + TITLES[state.tab] + ' · BloomPrint shop admin';
  // Redrawing keeps the cursor where it was.
  const a = document.activeElement; const keep = a && a.id && $('#main').contains(a) ? { id: a.id, at: a.selectionStart } : null;
  view();
  const bar = $('.savebar'); if (bar) bar.classList.toggle('on', state.dirty || !!bar.dataset.always);
  if (keep) { const el = document.getElementById(keep.id); if (el) { el.focus({ preventScroll: true }); try { if (keep.at != null) el.setSelectionRange(keep.at, keep.at); } catch (e) {} } }
}
function renderShell() {
  app.innerHTML = `<header><button id="menu" aria-label="Menu" aria-controls="side">☰</button><a href="#/home" aria-label="Admin home"><img src="/shop/img/brand/logo-white.png" alt="BloomPrint"></a>
    <div class="find" role="search"><input id="find" type="search" placeholder="Search everything" autocomplete="off" aria-label="Search everything"><div id="found" hidden></div></div></header>
  <div class="shell"><aside id="side"><nav id="nav" aria-label="Admin pages"></nav><div class="foot"><a href="/shop" target="_blank">View shop ↗</a><button class="linkish" id="out">Sign out</button></div></aside><div id="shade"></div><main id="main"></main></div>`;
  $('#menu').onclick = () => document.body.classList.toggle('menu');
  $('#shade').onclick = () => document.body.classList.remove('menu');
  $('#nav').onclick = (e) => { const a = e.target.closest('a'); if (!a) return; document.body.classList.remove('menu'); if (a.getAttribute('href') === location.hash) { e.preventDefault(); route(); } };
  $('#out').onclick = run(async () => { await api('/logout', {}); state.authed = false; state.dirty = false; state.partners = []; index = null; render(); });
  // Typing on a page with a Save button counts as an unsaved change.
  $('#main').addEventListener('input', (e) => {
    if (e.target.closest('.filters, [data-done]')) return;
    if (!(state.partner || state.editing || ['settings', 'content', 'orders'].includes(state.tab))) return;
    state.dirty = true; const bar = $('.savebar'); if (bar) bar.classList.add('on');
  });
  bindSearch();
}
function renderLogin() {
  document.title = 'BloomPrint shop admin';
  app.innerHTML = `<div class="login card"><img src="/shop/img/brand/logo-dark.png" alt="BloomPrint" style="height:28px"><h2 style="margin-top:16px">Admin sign in</h2>
  <form id="lf"><label>Password<input type="password" id="pw" autocomplete="current-password" required></label><p class="err" id="le" role="alert"></p><button class="b" style="width:100%">Sign in</button></form></div>`;
  $('#lf').onsubmit = async (e) => { e.preventDefault(); try { await api('/login', { password: $('#pw').value }); state.authed = true; await boot(); } catch (err) { $('#le').textContent = err.message; } };
}
let turn = 0; let lastLoad = 0; let seen = '';
async function load() {
  const mine = ++turn; const tab = state.tab;
  const get = { partners: api('/partners?kind=all').then((r) => r.items), summary: api('/summary') };
  if (tab === 'home') { get.events = api('/activity').then((r) => r.events); }
  if (tab === 'home' || tab === 'settings') get.settings = api('/settings');
  if (tab === 'orders') get.orders = loadOrders();
  if (tab === 'payments') get.payments = api('/payments').then((r) => r.payments);
  if (tab === 'products') get.products = api('/products').then((r) => r.products);
  if (tab === 'content') get.content = api('/content').then((r) => r.items);
  if (tab === 'customers') { get.customers = api('/customers?q=' + encodeURIComponent(state.cQuery)).then((r) => r.customers); get.notify = api('/notify').then((r) => r.requests); }
  const keys = Object.keys(get); const done = await Promise.allSettled(Object.values(get));
  if (mine !== turn || !state.authed) return;
  done.forEach((r, i) => { if (r.status === 'fulfilled') state[keys[i]] = r.value; });
  const bad = done.find((r) => r.status === 'rejected'); if (bad) toast(bad.reason.message);
  lastLoad = Date.now(); index = null;
  const now = state.hash + JSON.stringify(done.map((r) => r.value || 0));
  if (state.dirty) return; // never redraw over something being typed
  if (now === seen && $('#main').innerHTML && (!state.entry || state.partner || state.editing)) return;
  seen = now;
  openFromAddress();
  if (!bad && state.entry && ((TAB_KINDS[tab] && !state.partner && state.entry !== 'made') || (tab === 'products' && !state.editing))) { toast('That entry is not on the list any more.'); location.replace('#/' + tab); return; }
  render();
}
// Every open order, plus the latest 200 of any kind.
async function loadOrders() {
  const q = '&q=' + encodeURIComponent(state.oQuery);
  const [open, all] = await Promise.all([api('/orders?status=open' + q), api('/orders?status=all' + q)]);
  const have = new Set(all.orders.map((o) => o.code)); return [...all.orders, ...open.orders.filter((o) => !have.has(o.code))];
}
function view() {
  const m = $('#main');
  ({ home: vHome, orders: vOrders, payments: vPayments, products: vProducts, content: vContent, stockists: (el) => partnerView(el, 'stockist', ctx), makers: (el) => partnerView(el, 'maker', ctx), people: (el) => partnerView(el, 'person', ctx), customers: vCustomers, settings: vSettings })[state.tab](m);
}
window.addEventListener('hashchange', route);
window.addEventListener('beforeunload', (e) => { if (state.dirty) e.preventDefault(); });
// Coming back to this tab after a minute or more brings in anything new.
document.addEventListener('visibilitychange', () => { if (!document.hidden && state.authed && !state.dirty && Date.now() - lastLoad > 60000) load(); });
document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { const b = $('#p-save, #save, #s-save'); if (b) { e.preventDefault(); b.click(); } }
  if (e.key === '/' && !e.metaKey && !e.ctrlKey && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) && $('#find')) { e.preventDefault(); $('#find').focus(); }
  if (e.key === 'Escape') document.body.classList.remove('menu');
});

// ---------------- search everything ----------------
let index = null;
async function buildIndex() {
  const get = (p) => p.catch(() => []);
  const [products, orders, customers] = await Promise.all([get(api('/products').then((r) => r.products)), get(api('/orders?status=all').then((r) => r.orders)), get(api('/customers?q=').then((r) => r.customers))]);
  return [
    ...Object.entries(TITLES).map(([k, l]) => ({ type: 'Page', name: l, more: '', text: l, href: '#/' + k })),
    ...state.partners.map((p) => ({ type: { stockist: 'Stockist', maker: 'Manufacturer', person: p.role || 'Person' }[p.kind], name: p.name, more: LISTS[p.kind].status[p.status], text: words(p), href: entryLink(p) })),
    ...products.map((p) => ({ type: 'Product', name: p.name, more: PSTATUS[p.status], text: p.name + ' ' + p.cat + ' ' + p.key, href: '#/products/' + encodeURIComponent(p.key) })),
    ...orders.map((o) => ({ type: 'Order', name: o.code + ' · ' + o.name, more: STATUS[o.status], text: [o.code, o.name, o.email, o.tracking_number, ...o.items.map((i) => i.name)].join(' '), href: '#/orders/' + o.code })),
    ...customers.map((c) => ({ type: 'Customer', name: c.email, more: c.points + ' points', text: c.email, href: '#/customers/' + encodeURIComponent(c.email) }))
  ];
}
function bindSearch() {
  const box = $('#find'); const out = $('#found'); let at = 0; let list = [];
  const close = () => { out.hidden = true; };
  const draw = () => { out.innerHTML = list.map((x, i) => `<a href="${esc(x.href)}" class="${i === at ? 'on' : ''}"><span><b>${esc(x.name)}</b> <span class="muted">${esc(x.more)}</span></span><span class="muted">${esc(x.type)}</span></a>`).join('') || '<p class="muted">Nothing found.</p>'; out.hidden = false; };
  const search = async () => {
    const q = box.value.trim().toLowerCase(); if (!q) return close();
    const items = index || (index = await buildIndex()); if (box.value.trim().toLowerCase() !== q) return;
    const ws = q.split(/\s+/);
    const score = (x) => { const n = x.name.toLowerCase(); return n.startsWith(q) ? 0 : ws.every((w) => n.includes(w)) ? 1 : 2; };
    list = items.filter((x) => { const t = (x.name + ' ' + x.text).toLowerCase(); return ws.every((w) => t.includes(w)); }).sort((a, b) => score(a) - score(b)).slice(0, 10);
    at = 0; draw();
  };
  const go = (href) => { box.value = ''; box.blur(); close(); if (location.hash === href) route(); else location.hash = href; };
  box.oninput = search; box.onfocus = search;
  box.onkeydown = (e) => {
    if (e.key === 'Escape') { box.value = ''; close(); box.blur(); }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (list.length) { at = (at + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length; draw(); } }
    if (e.key === 'Enter' && !out.hidden && list[at]) go(list[at].href);
  };
  out.onmousedown = (e) => { const a = e.target.closest('a'); if (a) { e.preventDefault(); go(a.getAttribute('href')); } };
  out.onclick = (e) => e.preventDefault();
  box.onblur = close;
}

// ---------------- home ----------------
function vHome(m) {
  const s = state.summary || {}; const sv = s.services || {}; const cfg = state.settings || {};
  const todo = todoList(state.partners, state.todoOrder); const dueNow = todo.filter((t) => t.due && daysAway(t.due) <= 0).length;
  const waitingOnUs = state.partners.filter((p) => p.activity === 'Pending (waiting on us)' && p.status !== 'not_a_fit').length;
  const tile = (n, label, href, hot, extra = '') => `<a class="stat ${hot && n ? 'hot' : ''}" href="${href}" ${extra}><b>${n || 0}</b>${label}</a>`;
  // What happened: shop events from the server plus dated notes on partners, newest first.
  const shop = state.events.map((e) => ({ group: 'shop', at: e.at, title: e.title, text: e.text, link: e.type === 'order' ? '#/orders/' + e.code : e.type === 'payment' ? '#/payments' : '#/customers' }));
  const isNew = (e) => lastVisit && (e.saved ? toDate(e.saved) > lastVisit && dayOf(e.at) >= new Date(lastVisit).toLocaleDateString('en-CA') : toDate(e.at) > lastVisit);
  const feed = [...shop, ...partnerEvents(state.partners)].sort((a, b) => dayOf(b.at).localeCompare(dayOf(a.at)) || (b.saved || b.at).localeCompare(a.saved || a.at));
  const fresh = feed.filter(isNew).length;
  const kinds = [['all', 'All'], ['shop', 'Shop'], ['partners', 'Partners']];
  const picked = feed.filter((e) => state.feed === 'all' || e.group === state.feed); const list = picked.slice(0, state.feedAll ? 60 : 12);
  let day = '';
  const line = (e) => { const d = when(dayOf(e.at)); const head = d !== day ? `<h4>${d}</h4>` : ''; day = d; return `${head}<a class="event" href="${esc(e.link)}">${isNew(e) ? '<i class="dot" title="New since your last visit"></i>' : ''}<b>${esc(e.title)}</b> <span>${esc(short(e.text, 150))}</span></a>`; };
  const setup = [
    [!!(cfg.zelle && cfg.zelle.handle), 'Zelle email or phone', 'Add it in <a href="#/settings">Settings</a> so customers know where to pay.'],
    [sv.zelle_ingest, 'Zelle payments match themselves', 'Add ZELLE_INGEST_SECRET in Cloudflare (README step 5).'],
    [sv.email, 'Email sending (sign-in codes)', 'Add RESEND_API_KEY and MAIL_FROM (README step 6). Until then, Points sign-in is off.'],
    [sv.order_emails, 'Order emails to customers', 'Optional. Set SEND_ORDER_EMAILS to true once email works.'],
    [sv.shippo, 'Shippo labels', 'Add SHIPPO_API_KEY (README step 7). You can still ship and type tracking numbers by hand.'],
    [sv.images, 'Photo uploads', 'Optional. Connect an R2 bucket named IMAGES (README, optional step).']
  ];
  const left = setup.filter(([ok]) => !ok).length;
  m.innerHTML = `<div class="head"><h1>Home</h1><span class="muted">${new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })}</span></div>
  <div class="status-grid">
    ${tile(s.to_ship, 'Orders to ship', '#/orders', true, 'data-of="paid"')}
    ${tile(s.unmatched, 'Payments to check', '#/payments', true)}
    ${tile(s.awaiting, 'Waiting on Zelle', '#/orders', false, 'data-of="awaiting_payment"')}
    ${tile(dueNow, 'Follow-ups due', '#/home', true, 'data-jump="todo"')}
    ${tile(waitingOnUs, 'Makers waiting on us', '#/makers', true, 'data-waiting')}
  </div>
  <div class="cols">
    <section class="card" id="todo"><div class="head"><h2>To do <span class="muted">${todo.length || ''}</span></h2>${todo.length > 1 ? `<select id="todo-order" class="mini" aria-label="To do order">${[['oldest', 'Oldest contact first'], ['newest', 'Most recent contact first']].map(([k, l]) => `<option value="${k}" ${state.todoOrder === k ? 'selected' : ''}>${l}</option>`).join('')}</select>` : ''}</div>
      ${todo.map(todoRow).join('') || '<p class="muted">Nothing waiting. Next steps you add to a partner show up here.</p>'}
</section>
    <section class="card feed"><div class="head"><h2>Latest updates ${fresh ? `<span class="badge">${fresh} new</span>` : ''}</h2>${chips('feed', kinds, state.feed)}</div>
      ${list.map(line).join('') || '<p class="muted">Nothing yet. Orders, payments, sign-ups and partner notes appear here.</p>'}
      ${picked.length > 12 ? `<button class="linkish" id="feed-all">${state.feedAll ? 'Show fewer' : 'Show more'}</button>` : ''}</section>
  </div>
  <h2 class="gap">Partners at a glance</h2><div class="three">${pipeline(state.partners)}</div>
  <details class="card fold"><summary><b>Shop setup</b> <span class="muted">${left ? `${setup.length - left} of ${setup.length} done` : 'All done'}</span></summary>
    ${setup.map(([ok, label, help]) => `<div class="check"><span class="${ok ? 'ok' : 'no'}">${ok ? '✓' : '○'}</span><span>${label}${ok ? '' : ` <span class="muted">${help}</span>`}</span></div>`).join('')}
    <p class="muted">${s.customers || 0} points members · ${s.subscribers || 0} on the email list</p></details>`;
  bindTodos(m, ctx);
  if ($('#todo-order')) $('#todo-order').onchange = (e) => { state.todoOrder = e.target.value; render(); };
  $$('[data-of]').forEach((a) => a.onclick = () => { state.oFilter = a.dataset.of; state.oQuery = ''; });
  $('[data-jump]').onclick = (e) => { e.preventDefault(); $('#todo').scrollIntoView({ behavior: 'smooth', block: 'center' }); };
  $('[data-waiting]').onclick = () => setFilter('maker', { activity: 'Pending (waiting on us)' });
  $$('[data-pipe]').forEach((a) => a.onclick = () => { const [k, st] = a.dataset.pipe.split(':'); setFilter(k, { status: st }); });
  $$('[data-feed]').forEach((b) => b.onclick = () => { state.feed = b.dataset.feed; state.feedAll = false; render(); });
  if ($('#feed-all')) $('#feed-all').onclick = () => { state.feedAll = !state.feedAll; render(); };
}

// ---------------- orders ----------------
function vOrders(m) {
  const openOnes = ['awaiting_payment', 'paid', 'ready_for_pickup'];
  const count = (...k) => state.orders.filter((o) => k.includes(o.status)).length;
  const list = state.oFilter === 'all' ? state.orders : state.orders.filter((o) => (state.oFilter === 'open' ? openOnes.includes(o.status) : o.status === state.oFilter));
  const none = state.oQuery ? 'No orders match that search.' : state.oFilter === 'open' ? 'No open orders. New ones show up here on their own.' : 'No orders here yet.';
  m.innerHTML = `<div class="head"><h1>Orders</h1></div>
  ${chips('of', [['open', 'Open', count(...openOnes)], ...Object.entries(STATUS).map(([k, l]) => [k, l, count(k)]).filter(([k, , n]) => n || k === state.oFilter), ['all', 'All', state.orders.length]], state.oFilter)}
  <form class="filters" id="osf"><div class="search"><input id="oq" type="search" placeholder="Search code, name, email" value="${esc(state.oQuery)}" aria-label="Search orders"><button class="b ghost">Search</button></div></form>
  ${list.length ? list.map(orderCard).join('') : `<div class="card empty">${none}</div>`}`;
  $$('[data-of]').forEach((b) => b.onclick = () => { state.oFilter = b.dataset.of; render(); });
  $('#osf').onsubmit = (e) => { e.preventDefault(); state.oQuery = $('#oq').value.trim(); if (state.entry) { state.entry = ''; history.replaceState(null, '', '#/orders'); state.hash = '#/orders'; } reload(); };
  $$('[data-open]').forEach((el) => el.onclick = () => { state.open = state.open === el.dataset.open ? null : el.dataset.open; render(); });
  $$('[data-act]').forEach((b) => b.onclick = run(() => orderAction(b.dataset.code, b.dataset.act, b)));
}
function orderCard(o) {
  const a = o.address || {}; const isOpen = state.open === o.code; const r = state.rates[o.code];
  const head = `<div class="row" data-open="${o.code}" style="cursor:pointer;justify-content:space-between"><div><b>${o.code}</b> · ${esc(o.name)} <span class="muted">${esc(when(o.created_at))} · ${o.items.reduce((n, i) => n + i.qty, 0)} item(s)</span></div><div class="row"><span class="pill ${o.status}">${STATUS[o.status] || o.status}</span><b>${usd(o.total_cents)}</b></div></div>`;
  if (!isOpen) return `<div class="card">${head}</div>`;
  const items = o.items.map((i) => `<tr><td>${i.qty} ×</td><td>${esc(i.name)}${i.size ? ' · ' + esc(i.size) : ''}</td><td>${usd(i.price_cents * i.qty)}</td></tr>`).join('');
  const btn = (act, label, cls = '') => `<button class="b ${cls}" data-act="${act}" data-code="${o.code}">${label}</button>`;
  let actions = '';
  if (o.status === 'awaiting_payment' || o.status === 'expired') actions += btn('paid', 'Mark paid (checked bank)') + btn('cancelled', 'Cancel', 'warn');
  if (o.status === 'paid' && o.method === 'ship') {
    actions += o.label_url ? `<a class="b" href="${esc(o.label_url)}" target="_blank" style="text-decoration:none;display:inline-block">Print label</a>` : btn('rates', 'Get label rates', 'ghost');
    actions += btn('shipped', 'Mark shipped');
  }
  if (o.status === 'paid' && o.method === 'pickup') actions += btn('ready_for_pickup', 'Ready for pickup');
  if (o.status === 'ready_for_pickup' || o.status === 'shipped') actions += btn('completed', 'Mark completed', 'ghost');
  const rates = r ? `<h3>Label rates</h3>${r.rates.length ? r.rates.slice(0, 8).map((x) => `<div class="row" style="justify-content:space-between;border-bottom:1px solid #eee;padding:6px 0"><span>${esc(x.carrier)} ${esc(x.service)} ${x.days ? '· ' + x.days + ' days' : ''}</span><span class="row"><b>$${esc(x.amount)}</b><button class="b" data-act="buy" data-code="${o.code}" data-rate="${esc(x.id)}">Buy</button></span></div>`).join('') : '<p class="muted">No rates came back. ' + esc((r.messages || []).map((x) => x.text).join(' ')) + '</p>'}<p class="muted">Parcel ${r.parcel.length}×${r.parcel.width}×${r.parcel.height} in, ${r.parcel.weight_oz} oz. Change the default box in Settings.</p>` : '';
  return `<div class="card">${head}
  <div class="grid" style="margin-top:12px">
    <div><label>Customer</label>${esc(o.name)}<br>${esc(o.email)}${o.phone ? '<br>' + esc(o.phone) : ''}</div>
    <div><label>${o.method === 'pickup' ? 'Pickup' : 'Ship to'}</label>${o.method === 'pickup' ? 'Local pickup' : `${esc(a.line1)}${a.line2 ? '<br>' + esc(a.line2) : ''}<br>${esc(a.city)}, ${esc(a.state)} ${esc(a.zip)}`}</div>
    <div><label>Payment</label>Zelle memo: <b>${o.code}</b><br>${o.paid_at ? 'Paid ' + esc(whenIn(o.paid_at)) + (o.payment_ref ? ' · ref ' + esc(o.payment_ref) : '') : 'Not paid yet'}</div>
    ${o.tracking_number ? `<div><label>Tracking</label>${o.tracking_url ? `<a href="${esc(o.tracking_url)}" target="_blank">${esc(o.tracking_number)}</a>` : esc(o.tracking_number)} ${esc(o.carrier || '')}</div>` : ''}
  </div>
  <table style="margin-top:10px">${items}
    <tr><td></td><td class="muted">Shipping</td><td>${usd(o.shipping_cents)}</td></tr>
    ${o.discount_cents ? `<tr><td></td><td class="muted">Points (${o.points_used})</td><td>−${usd(o.discount_cents)}</td></tr>` : ''}
    ${o.tax_cents ? `<tr><td></td><td class="muted">Tax</td><td>${usd(o.tax_cents)}</td></tr>` : ''}
    <tr><td></td><td><b>Total</b></td><td><b>${usd(o.total_cents)}</b></td></tr></table>
  ${o.status === 'paid' && o.method === 'ship' && !o.tracking_number ? `<div class="grid"><div><label>Tracking number (if you didn't buy the label here)</label><input id="tn-${o.code}"></div><div><label>Carrier</label><input id="tc-${o.code}" placeholder="USPS, UPS…"></div></div>` : ''}
  <div class="row" style="margin-top:12px">${actions}</div>${rates}
  <label>Private notes</label><textarea id="nt-${o.code}" style="min-height:60px">${esc(o.notes)}</textarea><div class="row" style="margin-top:6px">${btn('notes', 'Save notes', 'ghost')}</div></div>`;
}
async function orderAction(code, act, b) {
  if (act === 'rates') { state.rates[code] = await api('/orders/' + code + '/rates', {}); return render(); }
  if (act === 'buy') {
    if (!confirm('Buy this label? Shippo charges your account for it.')) return;
    await api('/orders/' + code + '/label', { rate_id: b.dataset.rate }); delete state.rates[code]; toast('Label bought. Print it from the order.'); return reload();
  }
  if (act === 'notes') { await api('/orders/' + code + '/notes', { notes: $('#nt-' + code).value }); state.dirty = false; const o = state.orders.find((x) => x.code === code); if (o) o.notes = $('#nt-' + code).value; return toast('Notes saved'); }
  if (act === 'paid' && !confirm('Mark ' + code + ' paid? Only do this after you see the money in your bank.')) return;
  if (act === 'cancelled' && !confirm('Cancel ' + code + '? Any points it used go back to the customer.')) return;
  const body = { status: act };
  if (act === 'shipped') { const tn = $('#tn-' + code); if (tn && tn.value.trim()) { body.tracking_number = tn.value.trim(); body.carrier = $('#tc-' + code).value.trim(); } }
  await api('/orders/' + code + '/status', body); toast(code + ': ' + (STATUS[act] || act)); reload();
}

// ---------------- payments ----------------
function vPayments(m) {
  const un = state.payments.filter((p) => p.status === 'unmatched');
  const row = (p) => `<tr><td><span class="pill ${p.status}">${p.status === 'unmatched' ? 'Check' : p.status}</span></td><td><b>${usd(p.amount_cents)}</b><br><span class="muted">${esc(p.sender)}</span></td><td>${esc(p.memo) || '<span class="muted">no memo</span>'}<br><span class="muted">${esc(p.note)}</span></td><td class="hide-sm">${esc(when(p.sent_on || p.received_at) || p.sent_on)}<br><span class="muted">${esc(p.txn || '')}</span></td>
    <td>${p.status === 'unmatched' ? `<input id="pm-${p.id}" aria-label="Order code" placeholder="BLM-1001" value="${esc(p.order_code || '')}" style="width:110px"><div class="row" style="margin-top:4px"><button class="b" data-match="${p.id}">Match</button><button class="b ghost" data-ignore="${p.id}">Ignore</button></div>` : esc(p.order_code || '')}</td></tr>`;
  m.innerHTML = `<div class="head"><h1>Payments</h1></div><p class="muted">Bank alerts land here automatically. Payments with the right code and amount mark their order paid on their own. Anything else waits here for you.</p>
  ${un.length ? `<h3>Needs a look (${un.length})</h3><div class="card"><table>${un.map(row).join('')}</table></div>` : ''}
  <h3>Already handled</h3><div class="card">${state.payments.length > un.length ? `<table>${state.payments.filter((p) => p.status !== 'unmatched').map(row).join('')}</table>` : '<p class="muted">None yet.</p>'}</div>
  <details class="card fold"><summary><b>Paste a bank alert</b></summary><p class="muted">If an alert didn't come through, copy the text of the Chase email and paste it here.</p><textarea id="raw"></textarea><div class="row" style="margin-top:8px"><button class="b" id="paste">Record payment</button></div></details>`;
  $$('[data-match]').forEach((b) => b.onclick = run(async () => { const code = $('#pm-' + b.dataset.match).value.trim(); if (!code) throw new Error('Type the order code.'); await api('/payments/' + b.dataset.match + '/match', { order_code: code }); toast('Matched to ' + code.toUpperCase()); reload(); }));
  $$('[data-ignore]').forEach((b) => b.onclick = run(async () => { await api('/payments/' + b.dataset.ignore + '/match', { ignore: true }); reload(); }));
  $('#paste').onclick = run(async () => { const r = await api('/payments/paste', { raw: $('#raw').value }); toast(r.status === 'matched' ? 'Matched ' + r.order_code : 'Recorded: ' + r.note); reload(); });
}

// ---------------- products ----------------
function vProducts(m) {
  if (state.editing) return vProductEdit(m);
  const q = state.pQuery.toLowerCase(); const found = state.products.filter((p) => (p.name + ' ' + p.cat).toLowerCase().includes(q));
  const list = found.filter((p) => !state.pFilter || p.status === state.pFilter);
  const cats = [...new Set([...CATS, ...state.products.map((p) => p.cat)])];
  const row = (p) => `<a class="prod" href="#/products/${encodeURIComponent(p.key)}"><img src="${esc((p.imgs[0] || {}).src || '')}" alt="" loading="lazy"><div style="flex:1"><b>${esc(p.name)}</b><br><span class="muted">${p.price_cents ? usd(p.price_cents) : 'No price'}${p.sold_sizes.length ? ' · sold out in ' + esc(p.sold_sizes.join(', ')) : ''}</span></div><span class="pill ${p.status}">${PSTATUS[p.status]}</span></a>`;
  m.innerHTML = `<div class="head"><h1>Products</h1><a class="b" href="#/products/new">New product</a></div>
  ${chips('pf', [['', 'All', found.length], ...Object.entries(PSTATUS).map(([k, l]) => [k, l, found.filter((p) => p.status === k).length]).filter(([k, , n]) => n || k === state.pFilter)], state.pFilter)}
  <div class="filters"><div class="search"><input id="pq" type="search" placeholder="Search products" value="${esc(state.pQuery)}" aria-label="Search products"></div></div>
  ${cats.map((c) => { const ps = list.filter((p) => p.cat === c); return ps.length ? `<h3>${esc(c[0].toUpperCase() + c.slice(1))} <span class="muted">${ps.length}</span></h3><div class="card">${ps.map(row).join('')}</div>` : ''; }).join('') || `<div class="card empty">${state.products.length ? 'No products match.' : 'Loading…'}</div>`}
  <p class="muted">Products show on the shop in this order. Change it with the Sort number inside each product. Changes reach the site within about a minute.</p>`;
  $$('[data-pf]').forEach((b) => b.onclick = () => { state.pFilter = b.dataset.pf; render(); });
  $('#pq').oninput = (e) => { state.pQuery = e.target.value; render(); };
}
function vProductEdit(m) {
  const p = state.editing;
  const opt = (list, cur) => list.map(([k, l]) => `<option value="${k}" ${cur === k ? 'selected' : ''}>${l}</option>`).join('');
  m.innerHTML = `<a class="crumb" href="#/products">← Products</a><div class="head"><h1>${esc(p.name) || 'New product'}</h1>${p.isNew ? '' : `<a href="/shop/product/${esc(p.key)}" target="_blank">View on site ↗</a>`}</div>
  <div class="card" style="margin-top:12px">
    <div class="grid">
      <div><label>Name</label><input id="f-name" value="${esc(p.name)}"></div>
      <div><label>Product key (in the link; can't change later)</label><input id="f-key" value="${esc(p.key)}" ${p.isNew ? '' : 'disabled'} placeholder="e.g. mango-green"></div>
      <div><label>Price ($)</label><input id="f-price" inputmode="decimal" value="${p.price_cents ? (p.price_cents / 100).toFixed(2) : ''}"></div>
      <div><label>Status</label><select id="f-status">${opt(Object.entries(PSTATUS), p.status)}</select></div>
      <div><label>Category</label><select id="f-cat">${opt(CATS.map((c) => [c, c]), p.cat)}</select></div>
      <div><label>Size chart</label><select id="f-fit">${opt([['reg', 'Regular fit'], ['over', 'Oversized'], ['loose', 'Loose fit jeans'], ['', 'None']], p.fit)}</select></div>
      <div><label>Sort (lower shows first)</label><input id="f-sort" type="number" value="${p.sort}"></div>
      <div><label>Shipping weight per item (oz)</label><input id="f-weight" type="number" value="${p.weight_oz}"></div>
    </div>
    <label>Sizes (comma separated; leave empty for none)</label><input id="f-sizes" value="${esc(p.sizes.join(', '))}">
    <label>Sold-out sizes</label><div class="row" id="f-sold">${p.sizes.map((s) => `<label class="check" style="margin:0 10px 0 0;color:#111"><input type="checkbox" value="${esc(s)}" ${p.sold_sizes.includes(s) ? 'checked' : ''}> ${esc(s)}</label>`).join('') || '<span class="muted">No sizes</span>'}</div>
    <label>Small line above the name</label><input id="f-eyebrow" value="${esc(p.eyebrow)}">
    <label>Description (blank line between paragraphs)</label><textarea id="f-desc" style="min-height:140px">${esc(p.desc.join('\n\n'))}</textarea>
    <label>Details (one per line)</label><textarea id="f-details">${esc(p.details.join('\n'))}</textarea>
    <label class="check" style="color:#111;margin-top:12px"><input type="checkbox" id="f-swap" ${p.swap ? 'checked' : ''}> Show the second photo when someone hovers on the product</label>
  </div>
  <h3>Photos</h3><div class="card"><p class="muted">First photo is the main one. "Product shot" = white background (shown whole). "Photo" = lifestyle picture (fills the frame; focus sets which part stays in view, like 50% 20%).</p>
    <div class="imgs">${p.imgs.map((im, i) => `<div class="im"><img src="${esc(im.src)}" alt="" style="object-fit:${im.fit};object-position:${esc(im.pos)}">
      <select class="sm" data-imfit="${i}"><option value="product" ${im.fit === 'contain' ? 'selected' : ''}>Product shot</option><option value="photo" ${im.fit !== 'contain' ? 'selected' : ''}>Photo</option></select>
      <input class="sm" data-impos="${i}" value="${esc(im.pos)}" title="Focus">
      <div class="row" style="margin-top:6px;gap:4px"><button class="b ghost" data-imup="${i}" style="padding:3px 7px">↑</button><button class="b ghost" data-imdown="${i}" style="padding:3px 7px">↓</button><button class="b warn" data-imdel="${i}" style="padding:3px 7px">✕</button></div></div>`).join('')}</div>
    <div class="row" style="margin-top:10px"><input type="file" id="f-upload" accept="image/*" multiple style="width:auto"><span class="muted">or</span><input id="f-path" placeholder="/shop/img/photos/name.jpg" style="flex:1;min-width:160px"><button class="b ghost" id="f-addpath">Add</button></div>
  </div>
  ${p.isNew ? '' : '<button class="b warn" id="del">Delete product</button>'}
  <div class="savebar" ${p.isNew ? 'data-always="1"' : ''}><span>${p.isNew ? '' : 'You have unsaved changes'}</span>${p.isNew ? '' : '<button class="b ghost" id="p-undo">Discard</button>'}<button class="b" id="save">Save product</button></div>`;
  const collect = () => {
    state.dirty = true;
    p.name = $('#f-name').value.trim(); if (p.isNew) p.key = $('#f-key').value.trim().toLowerCase();
    p.price_cents = dollarsToCents($('#f-price').value); p.status = $('#f-status').value; p.cat = $('#f-cat').value; p.fit = $('#f-fit').value;
    p.sort = Number($('#f-sort').value) || 0; p.weight_oz = Number($('#f-weight').value) || 10;
    p.sizes = $('#f-sizes').value.split(',').map((s) => s.trim()).filter(Boolean);
    p.sold_sizes = $$('#f-sold input:checked').map((c) => c.value).filter((s) => p.sizes.includes(s));
    p.eyebrow = $('#f-eyebrow').value.trim(); p.desc = $('#f-desc').value.split(/\n\s*\n/).map((s) => s.trim()).filter(Boolean);
    p.details = $('#f-details').value.split('\n').map((s) => s.trim()).filter(Boolean); p.swap = $('#f-swap').checked;
    $$('[data-impos]').forEach((el) => { p.imgs[el.dataset.impos].pos = el.value.trim() || 'center'; });
  };
  if ($('#p-undo')) $('#p-undo').onclick = () => { state.dirty = false; ctx.reopen(); };
  $('#f-sizes').onchange = () => { collect(); render(); };
  $$('[data-imfit]').forEach((el) => el.onchange = () => { collect(); const im = p.imgs[el.dataset.imfit]; Object.assign(im, el.value === 'product' ? { fit: 'contain', blend: 'multiply' } : { fit: 'cover', blend: 'normal' }); render(); });
  const move = (i, d) => { collect(); const j = i + d; if (j < 0 || j >= p.imgs.length) return; [p.imgs[i], p.imgs[j]] = [p.imgs[j], p.imgs[i]]; render(); };
  $$('[data-imup]').forEach((b) => b.onclick = () => move(+b.dataset.imup, -1));
  $$('[data-imdown]').forEach((b) => b.onclick = () => move(+b.dataset.imdown, 1));
  $$('[data-imdel]').forEach((b) => b.onclick = () => { collect(); p.imgs.splice(+b.dataset.imdel, 1); render(); });
  $('#f-addpath').onclick = () => { collect(); const v = $('#f-path').value.trim(); if (v) { p.imgs.push(v.includes('/img/products/') ? { src: v, fit: 'contain', pos: 'center', blend: 'multiply' } : { src: v, fit: 'cover', pos: '50% 50%', blend: 'normal' }); render(); } };
  $('#f-upload').onchange = run(async (e) => {
    collect();
    for (const file of Array.from(e.target.files)) { toast('Uploading ' + file.name + '…'); const r = await api('/upload', await shrink(file)); p.imgs.push({ src: r.src, fit: 'cover', pos: '50% 50%', blend: 'normal' }); }
    render();
  });
  $('#save').onclick = run(async () => {
    collect();
    if (!p.name) throw new Error('Add a name.');
    if (p.status === 'active' && !p.price_cents) throw new Error('Add a price, or set the status to Coming soon.');
    const r = await api('/products/' + encodeURIComponent(p.key), { product: p }, 'PUT');
    toast('Saved'); state.dirty = false; state.products = (await api('/products')).products;
    if (p.isNew) location.hash = '#/products/' + encodeURIComponent(r.product.key); else ctx.reopen();
  });
  if ($('#del')) $('#del').onclick = run(async () => { if (!confirm('Delete ' + p.name + ' from the shop? This cannot be undone. To take it down for now, set the status to Hidden instead.')) return; await api('/products/' + encodeURIComponent(p.key), undefined, 'DELETE'); state.dirty = false; location.hash = '#/products'; });
}
// Resizes a photo in the browser before upload (max 1800px, JPEG) so pages stay fast.
function shrink(file) {
  return new Promise((resolve, reject) => {
    if (file.type === 'image/gif') return resolve(file);
    const img = new Image(); img.onload = () => {
      const s = Math.min(1, 1800 / Math.max(img.width, img.height)); const c = document.createElement('canvas');
      c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
      const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height);
      c.toBlob((b) => b ? resolve(b) : reject(new Error('Could not read that photo.')), 'image/jpeg', 0.86);
    };
    img.onerror = () => reject(new Error('Could not read that photo.')); img.src = URL.createObjectURL(file);
  });
}

// ---------------- content ----------------
function vContent(m) {
  const by = (t) => state.content.filter((c) => c.type === t);
  m.innerHTML = `<div class="head"><h1>Diary &amp; community</h1></div><h2>Diary</h2><div class="card">
    ${by('diary').sort((a, b) => b.data.date.localeCompare(a.data.date)).map((c) => `<div class="row" style="justify-content:space-between;border-bottom:1px solid #f0f0f0;padding:6px 0"><span><b>${esc(c.data.title)}</b> <span class="muted">${esc(when(c.data.date))}</span></span><span class="row"><button class="b ghost" data-edit="${c.id}">Edit</button><button class="b warn" data-del="${c.id}">Delete</button></span></div>`).join('') || '<p class="muted">No entries yet.</p>'}
    <h3 id="dh">New entry</h3><input type="hidden" id="d-id"><div class="grid"><div><label>Date</label><input type="date" id="d-date" value="${today()}"></div><div><label>Title</label><input id="d-title"></div></div>
    <label>Text</label><textarea id="d-body"></textarea><label>Photo (optional)</label><div class="row"><input id="d-img" placeholder="/shop/img/photos/…" style="flex:1"><input type="file" id="d-up" accept="image/*" style="width:auto"></div>
    <div class="row" style="margin-top:10px"><button class="b" id="d-save">Save entry</button></div></div>
  <h2>Community photos</h2><div class="card"><div class="imgs">${by('community').map((c) => `<div class="im"><img src="${esc(c.data.src)}" alt="" style="object-fit:cover"><div class="muted">${esc(c.data.alt)}</div><button class="b warn" data-del="${c.id}" style="padding:3px 7px;margin-top:4px">Remove</button></div>`).join('')}</div>
    <div class="grid" style="margin-top:10px"><div><label>Photo</label><div class="row"><input id="c-src" placeholder="/shop/img/photos/…" style="flex:1"><input type="file" id="c-up" accept="image/*" style="width:auto"></div></div><div><label>Describe it (for screen readers)</label><input id="c-alt"></div></div>
    <div class="row" style="margin-top:10px"><button class="b" id="c-save">Add photo</button></div></div>
  <h2>Community Instagram handles</h2><div class="card"><div class="row">${by('handle').map((c) => `<span class="pill" style="padding:6px 10px">@${esc(c.data.handle)} <a href="#" data-del="${c.id}" style="color:#b3261e;margin-left:4px">✕</a></span>`).join('')}</div>
    <div class="row" style="margin-top:10px"><input id="h-new" placeholder="@handle" style="flex:1"><button class="b" id="h-save">Add</button></div></div>`;
  $$('[data-del]').forEach((b) => b.onclick = run(async (e) => { e.preventDefault(); if (!confirm('Remove this from the site?')) return; await api('/content/' + b.dataset.del, undefined, 'DELETE'); reload(); }));
  $$('[data-edit]').forEach((b) => b.onclick = () => { const c = state.content.find((x) => x.id === +b.dataset.edit); $('#d-id').value = c.id; $('#d-date').value = c.data.date; $('#d-title').value = c.data.title; $('#d-body').value = c.data.body; $('#d-img').value = c.data.img || ''; $('#dh').textContent = 'Edit entry'; $('#dh').scrollIntoView({ behavior: 'smooth' }); });
  const up = (fileEl, target) => { fileEl.onchange = run(async () => { const f = fileEl.files[0]; if (!f) return; toast('Uploading…'); target.value = (await api('/upload', await shrink(f))).src; }); };
  up($('#d-up'), $('#d-img')); up($('#c-up'), $('#c-src'));
  $('#d-save').onclick = run(async () => { await api('/content', { id: $('#d-id').value || undefined, type: 'diary', data: { date: $('#d-date').value, title: $('#d-title').value, body: $('#d-body').value, img: $('#d-img').value } }); toast('Diary saved'); reload(); });
  $('#c-save').onclick = run(async () => { await api('/content', { type: 'community', sort: by('community').length, data: { src: $('#c-src').value, alt: $('#c-alt').value } }); reload(); });
  $('#h-save').onclick = run(async () => { await api('/content', { type: 'handle', sort: by('handle').length, data: { handle: $('#h-new').value } }); reload(); });
}

// ---------------- customers ----------------
function vCustomers(m) {
  m.innerHTML = `<div class="head"><h1>Customers &amp; points</h1><a class="b ghost" href="/shop/api/admin/subscribers.csv" style="text-decoration:none">Download email list (CSV)</a></div>
  <form class="filters" id="csf"><div class="search"><input id="cq" type="search" placeholder="Search email" value="${esc(state.cQuery)}" aria-label="Search customers"><button class="b ghost">Search</button></div></form>
  ${state.customers.length ? '' : `<div class="card empty">${state.cQuery ? 'No customer matches that search.' : 'No points members yet. They appear here after signing up on the shop.'}</div>`}
  <div class="card" ${state.customers.length ? '' : 'hidden'}><table><tr><th>Email</th><th>Points</th><th class="hide-sm">Joined</th><th>Adjust</th></tr>
  ${state.customers.map((c) => `<tr><td>${esc(c.email)}${c.verified ? '' : ' <span class="muted">(not signed in yet)</span>'}${c.marketing ? '' : ' <span class="muted">· no emails</span>'}</td><td><b>${c.points}</b></td><td class="hide-sm">${esc(when(c.created_at))}</td>
    <td><div class="row"><input id="pd-${c.id}" placeholder="+50 or -20" style="width:100px"><input id="pr-${c.id}" placeholder="Reason" style="width:130px"><button class="b" data-pts="${c.id}">Apply</button></div></td></tr>`).join('')}</table></div>
  ${state.notify.length ? `<h3>"Notify me" requests</h3><div class="card"><table>${state.notify.map((n) => `<tr><td><b>${esc(n.product)}</b></td><td>${n.n}</td><td class="muted">${esc(n.emails)}</td></tr>`).join('')}</table></div>` : ''}`;
  $('#csf').onsubmit = (e) => { e.preventDefault(); state.cQuery = $('#cq').value.trim(); reload(); };
  $$('[data-pts]').forEach((b) => b.onclick = run(async () => { const id = b.dataset.pts; await api('/customers/' + id + '/points', { delta: Number($('#pd-' + id).value), reason: $('#pr-' + id).value }); toast('Points updated'); reload(); }));
}

// ---------------- settings ----------------
function vSettings(m) {
  const s = state.settings; if (!s) { m.innerHTML = '<p>Loading…</p>'; return; }
  const sf = s.ship_from || {}; const pc = s.parcel || {};
  m.innerHTML = `<div class="head"><h1>Settings</h1></div>
  <div class="chips">${[['zelle', 'Zelle'], ['ship', 'Shipping'], ['points', 'Points'], ['tax', 'Tax & links'], ['policy', 'Policy']].map(([k, l]) => `<button data-go="${k}">${l}</button>`).join('')}</div>
  <h3 id="g-zelle">Zelle</h3><div class="card"><div class="grid"><div><label>Zelle email or phone customers pay</label><input id="s-zh" value="${esc(s.zelle.handle)}"></div><div><label>Name customers will see in Zelle</label><input id="s-zn" value="${esc(s.zelle.name)}"></div><div><label>Hold unpaid orders for (hours)</label><input id="s-hold" type="number" value="${s.hold_hours}"></div></div></div>
  <h3 id="g-ship">Shipping</h3><div class="card"><div class="grid"><div><label>Flat shipping ($)</label><input id="s-flat" value="${(s.shipping.flat_cents / 100).toFixed(2)}"></div><div><label>Free shipping over ($, 0 = never)</label><input id="s-free" value="${(s.shipping.free_over_cents / 100).toFixed(2)}"></div></div>
    <label class="check" style="color:#111;margin-top:12px"><input type="checkbox" id="s-pick" ${s.shipping.pickup ? 'checked' : ''}> Offer free local pickup</label>
    <label>Pickup location and note (shown at checkout and in pickup emails)</label><input id="s-pnote" value="${esc(s.shipping.pickup_note)}">
    <h3>Ship-from address (for labels; private)</h3><div class="grid">${[['name', 'Name'], ['line1', 'Street'], ['line2', 'Apt / suite'], ['city', 'City'], ['state', 'State'], ['zip', 'ZIP'], ['phone', 'Phone'], ['email', 'Email']].map(([k, l]) => `<div><label>${l}</label><input id="sf-${k}" value="${esc(sf[k] || '')}"></div>`).join('')}</div>
    <h3>Default box (inches)</h3><div class="grid">${['length', 'width', 'height'].map((k) => `<div><label>${k[0].toUpperCase() + k.slice(1)}</label><input id="pc-${k}" type="number" value="${pc[k] || ''}"></div>`).join('')}</div></div>
  <h3 id="g-points">Bloom Points</h3><div class="card"><div class="grid"><div><label>Sign-up bonus (points)</label><input id="s-bonus" type="number" value="${s.points.signup_bonus}"></div><div><label>Points earned per $1</label><input id="s-earn" type="number" value="${s.points.earn_per_dollar}"></div><div><label>Points worth $1 off</label><input id="s-w" type="number" value="${s.points.w_per_dollar}"></div></div></div>
  <h3 id="g-tax">Tax &amp; links</h3><div class="card"><div class="grid"><div><label>Sales tax (%)</label><input id="s-tax" value="${(s.tax_bps / 100).toFixed(3)}"></div><div><label>Instagram link</label><input id="s-ig" value="${esc(s.instagram)}"></div></div><p class="muted">Ask your accountant which sales tax applies to online clothing orders before launch.</p></div>
  <h3 id="g-policy">Shipping &amp; returns policy (shown on product pages)</h3><div class="card"><label>Blank line between paragraphs</label><textarea id="s-policy" style="min-height:200px">${esc((s.policy || []).join('\n\n'))}</textarea></div>
  <div class="savebar"><span>You have unsaved changes</span><button class="b ghost" id="s-undo">Discard</button><button class="b" id="s-save">Save settings</button></div>`;
  $('#s-undo').onclick = () => { state.dirty = false; render(); };
  $$('[data-go]').forEach((b) => b.onclick = () => $('#g-' + b.dataset.go).scrollIntoView({ behavior: 'smooth' }));
  $('#s-save').onclick = run(async () => {
    const v = (id) => $('#' + id).value.trim();
    const body = {
      zelle: { handle: v('s-zh'), name: v('s-zn') }, hold_hours: Math.max(1, Number(v('s-hold')) || 48),
      shipping: { flat_cents: dollarsToCents(v('s-flat')), free_over_cents: dollarsToCents(v('s-free')), pickup: $('#s-pick').checked, pickup_note: v('s-pnote') },
      ship_from: Object.fromEntries(['name', 'line1', 'line2', 'city', 'state', 'zip', 'phone', 'email'].map((k) => [k, v('sf-' + k)])),
      parcel: Object.fromEntries(['length', 'width', 'height'].map((k) => [k, Number(v('pc-' + k)) || 1])),
      points: { signup_bonus: Number(v('s-bonus')) || 0, earn_per_dollar: Number(v('s-earn')) || 0, w_per_dollar: Math.max(1, Number(v('s-w')) || 20) },
      tax_bps: Math.round((parseFloat(v('s-tax')) || 0) * 100), instagram: v('s-ig'),
      policy: $('#s-policy').value.split(/\n\s*\n/).map((x) => x.trim()).filter(Boolean)
    };
    state.settings = await api('/settings', body, 'PUT'); state.dirty = false; toast('Settings saved'); render();
  });
}

boot();
