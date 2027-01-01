// Stockists, manufacturers, and models/influencers: private lists in the admin portal.
import { esc, usd, dollarsToCents, short, today, when, whenIn, daysAway, toast, run, chips } from './util.js';

const COMMS = ['comms', 'Discussion history', 'Add note', [['date', 'Date', 'date'], ['who', 'From / with'], ['summary', 'What was said', 'area']], (r) => [r.date, r.who, r.summary]];
const ACTIONS = ['actions', 'Action items', 'Add action', [['task', 'What needs doing'], ['owner', 'Who'], ['due', 'Due', 'date'], ['done', 'Done', 'check']], (r) => [r.done ? 'Done' : r.due ? 'Due ' + whenIn(r.due) : 'No date', r.task, r.owner]];
// Sizes kept for each model or influencer.
const SIZES = [['jacket_size', 'Jacket size'], ['shirt_size', 'Shirt size'], ['hoodie_size', 'Hoodie size'], ['sweater_size', 'Sweater size'], ['jeans_size', 'Jeans size (e.g. 32x32)'], ['trousers_size', 'Trousers size (e.g. 32x32)'], ['shoe_size', 'Shoe size (e.g. US 10)']];
// What an order with a manufacturer was for.
const ORDER_TYPES = ['Production', 'Sample', 'Labels / trims'];
export const LISTS = {
  stockist: {
    title: 'Stockists', one: 'store', tab: 'stockists', sort: 'next',
    status: { draft: 'Draft', sent: 'Sent', replied: 'Replied', interested: 'Interested', ordering: 'Ordering', passed: 'Passed' },
    fields: [['contact', 'Contact person'], ['email', 'Email', 'email'], ['phone', 'Phone'], ['website', 'Website'], ['city', 'City'], ['country', 'Country'], ['sent_on', 'Email sent on', 'date'], ['replied_on', 'They replied on', 'date'], ['follow_up_on', 'Follow up on', 'date'], ['notes', 'Notes (terms, samples, line sheet…)', 'area']],
    logs: [ACTIONS, COMMS, ['orders', 'Orders from this store', 'Add order', [['date', 'Date', 'date'], ['items', 'Items and sizes'], ['qty', 'Quantity', 'number'], ['total_cents', 'Wholesale total ($)', 'money'], ['paid', 'Paid', 'check']], (r) => [r.date, r.items, [r.total_cents && usd(r.total_cents), r.paid ? 'paid' : 'not paid'].filter(Boolean).join(' · ')]]],
    sub: (p) => [p.city, p.country].filter(Boolean).join(', '),
    csv: ['name', 'status', 'contact', 'email', 'phone', 'website', 'city', 'country', 'sent_on', 'replied_on', 'follow_up_on', 'order_count', 'order_total', 'notes']
  },
  maker: {
    title: 'Manufacturers', one: 'manufacturer', tab: 'makers', sort: 'next',
    status: { researching: 'Researching', contacted: 'Contacted', replied: 'Replied', sampling: 'Sampling', approved: 'Approved', not_a_fit: 'Not a fit' },
    fields: [['activity', 'Active or pending?', 'select', ['', 'Active', 'Pending (waiting on them)', 'Pending (waiting on us)', 'Inactive']], ['contact', 'Contact person'], ['email', 'Email', 'email'], ['phone', 'Phone'], ['website', 'Website'], ['region', 'Region (e.g. Japan, Portugal)'], ['location', 'Location (city / address)'], ['makes', 'What they can produce', 'area'], ['details', 'Site details (fabrics, methods, capabilities)', 'area'], ['moq', 'Minimum order'], ['sample_cost', 'Sample cost'], ['unit_price', 'Unit price'], ['lead_time', 'Lead time'], ['contacted_on', 'First contacted on', 'date'], ['replied_on', 'They replied on', 'date'], ['follow_up_on', 'Follow up on', 'date'], ['notes', 'Notes', 'area']],
    logs: [
      ACTIONS, COMMS,
      ['samples', 'Sampling', 'Add sample step', [['date', 'Date', 'date'], ['item', 'Item'], ['stage', 'Stage', 'select', ['Requested', 'Tech pack sent', 'Quoted', 'Sample paid', 'In production', 'Shipped to us', 'Received', 'Revisions', 'Approved', 'Dropped']], ['cost', 'Cost (with currency)'], ['note', 'Notes', 'area']], (r) => [r.date, [r.item, r.note].filter(Boolean).join(': '), [r.stage, r.cost].filter(Boolean).join(' · ')]],
      ['pricing', 'Product pricing', 'Add price', [['product', 'Product'], ['price', 'Unit price (with currency)'], ['moq', 'Minimum quantity'], ['note', 'Notes']], (r) => ['', r.product, [r.price, r.moq && 'min ' + r.moq].filter(Boolean).join(' · ')]],
      ['orders', 'Past orders', 'Add order', [['date', 'Date', 'date'], ['type', 'Production or sample?', 'select', ORDER_TYPES], ['number', 'Order number'], ['qty', 'Total pieces', 'number'], ['cost', 'Total cost (with currency)'], ['stage', 'Stage', 'select', ['Ordered', 'In production', 'Shipped', 'Received', 'Cancelled']], ['items', 'Items, one per line, like: 25 x Ginger T-Shirt (S 8, M 12, L 5)', 'area'], ['note', 'Notes'], ['paid', 'Paid', 'check']], (r) => [r.date, [r.items, r.note].filter(Boolean).join('\n'), [r.type, r.number && '#' + r.number, r.qty && r.qty + (r.qty === 1 ? ' piece' : ' pieces'), r.stage, r.cost, r.paid ? 'paid' : 'not paid'].filter(Boolean).join(' · ')]]
    ],
    sub: (p) => [p.region, p.makes].filter(Boolean).join(' · '),
    csv: ['name', 'status', 'contact', 'email', 'phone', 'website', 'region', 'location', 'makes', 'details', 'moq', 'sample_cost', 'unit_price', 'lead_time', 'contacted_on', 'replied_on', 'follow_up_on', 'notes']
  },
  person: {
    title: 'Models & Influencers', one: 'person', tab: 'people', sort: 'next',
    status: { prospect: 'To contact', contacted: 'Contacted', to_send: 'To send', sent: 'Sent', delivered: 'Delivered', posted: 'Posted', passed: 'Passed' },
    fields: [['role', 'Type', 'select', ['', 'Model', 'Influencer', 'Both', 'Stylist', 'Athlete', 'Photographer / film', 'Creative']], ['sport', 'Type of athlete (pick or type your own)', 'pick', ['Skater', 'Basketball player', 'Basketball coach', 'Football player', 'Soccer player', 'Baseball player', 'Tennis player', 'Pickleball player', 'Padel player', 'Runner', 'Track athlete', 'Boxer', 'Golfer', 'Surfer', 'Cyclist', 'Swimmer']], ['audience', 'Followers'], ['audience_on', 'Followers checked on', 'date'], ['content', 'What they create', 'area'], ['why', 'Why connect with them', 'area'], ['instagram', 'Instagram'], ['email', 'Email', 'email'], ['phone', 'Phone'], ['stylist', 'Stylist'], ['stylist_instagram', 'Stylist Instagram'], ['height', 'Height'], ['size', 'Usual size'], ...SIZES, ['address', 'Mailing address', 'area'], ['location', 'Location'], ['follow_up_on', 'Follow up on', 'date'], ['notes', 'Notes', 'area']],
    logs: [ACTIONS, COMMS, ['sends', 'Product sent', 'Add shipment', [['sent_on', 'Sent', 'date'], ['delivered_on', 'Delivered', 'date'], ['items', 'Items and sizes', 'area'], ['tracking', 'Tracking number'], ['value', 'Value'], ['note', 'Notes (posts, feedback)']], (r) => [r.delivered_on || r.sent_on, r.items, [r.delivered_on ? 'delivered' : r.sent_on ? 'sent' : 'not sent', r.tracking && 'tracking ' + r.tracking].filter(Boolean).join(' · ')]]],
    sub: (p) => [p.role, p.sport, p.audience && p.audience + ' followers', p.location].filter(Boolean).join(' · '),
    csv: ['name', 'starred', 'status', 'role', 'sport', 'audience', 'audience_on', 'content', 'why', 'instagram', 'email', 'phone', 'stylist', 'stylist_instagram', 'height', 'size', ...SIZES.map(([k]) => k), 'address', 'location', 'shipments', 'follow_up_on', 'notes']
  }
};
// One colour per status, meaning the same thing on every list (green = the goal, grey = not started).
const TONE = { draft: 'grey', prospect: 'grey', researching: 'grey', contacted: 'blue', replied: 'yellow', to_send: 'orange', interested: 'orange', sent: 'purple', sampling: 'purple', delivered: 'teal', posted: 'green', ordering: 'green', approved: 'green', passed: 'off', not_a_fit: 'off' };
export const TAB_KINDS = { stockists: 'stockist', makers: 'maker', people: 'person' };
export const entryLink = (p) => '#/' + LISTS[p.kind].tab + '/' + p.id;
const filters = { stockist: {}, maker: {}, person: {} };
export const setFilter = (kind, f) => { filters[kind] = { ...f }; };

// "Portugal / US" and "USA (Portland, OR)" count under each country they name.
const places = (v) => String(v || '').replace(/\(.*?\)/g, '').split('/').map((x) => x.trim()).filter(Boolean).map((x) => (['US', 'New York'].includes(x) ? 'USA' : x));
// The extra drop-downs on each list: [key, label, values an entry has].
const FACETS = {
  stockist: [['country', 'All countries', (p) => places(p.country)], ['city', 'All cities', (p) => places(p.city)]],
  maker: [['region', 'All countries / regions', (p) => places(p.region)], ['made', 'Any order history', (p) => [(p.orders || []).length ? 'Ordered from before' : 'No orders yet']], ['activity', 'Active and pending', (p) => [p.activity].filter(Boolean)], ['todo', 'Any next step', (p) => [openActions(p).length ? 'Has open action items' : 'No open action items']]],
  person: [['role', 'All types', (p) => [p.role].filter(Boolean)], ['sport', 'All sports', (p) => String(p.sport || '').split('/').map((x) => x.trim()).filter(Boolean)], ['location', 'All locations', (p) => places(p.location)], ['size', 'All sizes', (p) => [p.size].filter(Boolean)]]
};
// Everything written on an entry, without the field names, so a search for "email" doesn't match every row.
export const words = (v) => (v && typeof v === 'object' ? Object.values(v).map(words).join(' ') : String(v == null ? '' : v));
const newest = (list) => [...(list || [])].sort((a, b) => (b.date || '').localeCompare(a.date || ''));
const handle = (v) => String(v || '').trim().replace(/^@/, '').replace(/^https?:\/\/(www\.)?instagram\.com\//i, '').replace(/[/?].*$/, '');
const latest = (p, k) => (p.sends || []).map((s) => s[k]).filter(Boolean).sort().pop() || '';
const shipments = (p) => (p.sends || []).map((s) => [s.sent_on, s.delivered_on && 'delivered ' + s.delivered_on, s.items, s.tracking && 'tracking ' + s.tracking, s.value].filter(Boolean).join(', ')).join(' | ');
const link = (u) => (/^https?:\/\//i.test(u) ? u : 'https://' + u);
const closed = (p) => ['passed', 'not_a_fit'].includes(p.status);
const openActions = (p) => (p.actions || []).filter((a) => !a.done).sort((a, b) => urgency(a.due) - urgency(b.due) || (a.due || '9999').localeCompare(b.due || '9999'));
const total = (p) => (p.orders || []).reduce((n, o) => n + (o.total_cents || 0), 0);
export const pill = (p) => `<span class="pill tone ${TONE[p.status]}">${LISTS[p.kind].status[p.status]}</span>`;
// The last day anything happened with someone (never a future date).
const lastActive = (p) => [p.contacted_on, p.sent_on, p.replied_on, latest(p, 'sent_on'), latest(p, 'delivered_on'), ...['comms', 'samples', 'orders'].flatMap((k) => (p[k] || []).map((x) => x.date))].filter((d) => d && d <= today()).sort().pop() || '';

// The last day we were in touch: the newest note, or the emailed / contacted / replied dates.
const lastContact = (p) => [p.contacted_on, p.sent_on, p.replied_on, ...(p.comms || []).map((c) => c.date)].filter((d) => d && d <= today()).sort().pop() || '';
// Due today comes first, then overdue, then everything else.
const urgency = (due) => (!due || daysAway(due) > 0 ? 2 : daysAway(due) === 0 ? 0 : 1);
// How long since we were in touch: the "Last contact" filter on each list.
const CONTACTED = { today: ['Today', (n) => n === 0], week: ['Last 7 days', (n) => n < 7], month: ['Last 30 days', (n) => n < 30], older: ['Over 30 days ago', (n) => n >= 30 && n < Infinity], never: ['No contact yet', (n) => n === Infinity] };
const sinceContact = (p) => { const d = lastContact(p); return d ? -daysAway(d) : Infinity; };
// Open action items and follow-ups. Due today and overdue stay on top; the rest go by last contact, oldest or newest first
// (never contacted go last). Used on Home and on each list.
export function todoList(partners, order = 'oldest') {
  return partners.filter((p) => !closed(p)).flatMap((p) => {
    const acts = (p.actions || []).map((a, i) => ({ p, i, task: a.task, owner: a.owner, due: a.due, done: a.done })).filter((a) => !a.done);
    const covered = !p.follow_up_on || acts.some((a) => a.due === p.follow_up_on);
    return covered ? acts : [...acts, { p, i: -1, task: 'Follow up', owner: '', due: p.follow_up_on }];
  }).map((t) => ({ ...t, last: lastContact(t.p) })).sort((a, b) => urgency(a.due) - urgency(b.due) || (order === 'newest' ? b.last.localeCompare(a.last) : 0) || (a.last || '9999').localeCompare(b.last || '9999') || a.p.name.localeCompare(b.p.name) || (a.due || '9999').localeCompare(b.due || '9999'));
}
const fullDate = (d) => new Date(d + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
export const todoRow = (t) => { const late = t.due && daysAway(t.due) < 0; const soon = t.due && daysAway(t.due) === 0;
  return `<div class="todo"><input type="checkbox" data-done="${t.p.id}" ${t.i < 0 ? 'data-follow="1"' : ''} data-task="${esc(t.task)}" data-due="${esc(t.due || '')}" aria-label="Mark done: ${esc(t.task)}"><a href="${entryLink(t.p)}"><b>${esc(t.p.name)}</b><span>${esc(t.task)}</span></a><span class="due">${t.last ? 'Last contact ' + fullDate(t.last) : 'No contact yet'}${t.due ? `<br><span class="${late ? 'late' : soon ? 'soon' : ''}">${late ? 'Overdue, was due ' : 'Due '}${whenIn(t.due)}</span>` : ''}</span></div>`; };
// Re-reads the entry before changing one thing on it, so nothing saved elsewhere is overwritten.
async function change(ctx, id, fn) {
  const p = (await ctx.api('/partners?kind=all')).items.find((x) => x.id === Number(id));
  if (!p) throw new Error('That entry is no longer on the list.');
  fn(p); await ctx.api('/partners', { kind: p.kind, item: p }); await ctx.reload();
}
export function bindTodos(el, ctx) {
  el.querySelectorAll('[data-done]').forEach((b) => { b.onchange = async () => {
    const { done: id, follow, task, due } = b.dataset; const want = b.checked;
    if (ctx.state.dirty) { const box = b.closest('.log') && b.closest('.log').querySelector('[data-col="done"]'); if (box) box.checked = want; return; } // saved with the rest
    b.disabled = true;
    const set = (done) => change(ctx, id, (p) => {
      if (follow) { p.follow_up_on = done ? '' : due; return; }
      const a = (p.actions || []).find((x) => x.task === task && (x.due || '') === due && !!x.done !== done); if (!a) throw new Error('That item has changed. Open the entry to update it.'); a.done = done;
    });
    try { await set(want); toast(want ? 'Marked done' : 'Marked not done', 'Undo', () => set(!want).catch((e) => toast(e.message))); } catch (e) { b.checked = !want; b.disabled = false; toast(e.message); }
  }; });
}

// "Mark emailed today" and its Undo, on the store list and on a store's own page.
const unsend = (p) => (p.kind === 'stockist' && p.sent_on ? `<button class="linkish" data-unsent="${p.id}">Undo emailed</button>` : '');
function bindEmailed(el, ctx) {
  const set = (id, day) => change(ctx, id, (p) => { p.sent_on = day; if (day && p.status === 'draft') p.status = 'sent'; if (!day && p.status === 'sent') p.status = 'draft'; });
  const safe = () => { if (ctx.state.dirty) throw new Error('Save or discard your changes first.'); };
  el.querySelectorAll('[data-emailed]').forEach((b) => { b.onclick = run(async () => { safe(); const id = b.dataset.emailed; await set(id, today()); toast('Marked emailed today', 'Undo', () => set(id, '').catch((e) => toast(e.message))); }); });
  el.querySelectorAll('[data-unsent]').forEach((b) => { b.onclick = run(async () => {
    safe(); const id = b.dataset.unsent; const was = ctx.state.partners.find((p) => p.id === Number(id)).sent_on;
    await set(id, ''); toast('Back to not emailed', 'Put it back', () => set(id, was).catch((e) => toast(e.message)));
  }); });
}

// What happened with partners, for the updates feed on Home.
export function partnerEvents(partners) {
  const out = [];
  for (const p of partners) {
    const add = (date, text) => { if (date && date <= today()) out.push({ group: 'partners', at: date, saved: p.updated_at, title: p.name, text, link: entryLink(p) }); };
    (p.comms || []).forEach((c) => add(c.date, (c.who ? c.who + ': ' : '') + (c.summary || '')));
    (p.samples || []).forEach((s) => add(s.date, 'Sample: ' + [s.item, s.stage].filter(Boolean).join(', ')));
    (p.orders || []).forEach((o) => add(o.date, 'Order: ' + (o.items || '')));
    (p.sends || []).forEach((s) => { add(s.sent_on, 'Sent ' + (s.items || 'product')); add(s.delivered_on, 'Delivered: ' + (s.items || 'product')); });
    if (p.sent_on && !(p.comms || []).some((c) => c.date === p.sent_on)) add(p.sent_on, 'Email sent');
    if (p.kind === 'stockist' && p.replied_on && !(p.comms || []).some((c) => c.date === p.replied_on)) add(p.replied_on, 'Replied');
  }
  return out;
}
export const pipeline = (partners) => Object.entries(LISTS).map(([kind, L]) => {
  const all = partners.filter((p) => p.kind === kind);
  return `<div class="card pipe"><a href="#/${L.tab}" data-pipe="${kind}:"><b>${L.title}</b><span class="muted">${all.length}</span></a>${Object.entries(L.status).map(([k, l]) => { const n = all.filter((p) => p.status === k).length; return n ? `<a href="#/${L.tab}" data-pipe="${kind}:${k}"><span>${l}</span><span class="bar tone ${TONE[k]}"><i style="width:${Math.round(100 * n / all.length)}%"></i></span><b>${n}</b></a>` : ''; }).join('')}</div>`;
}).join('');

// Outline when off, solid gold when on, like Gmail.
const starIcon = (on) => `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="currentColor"><path d="${on ? 'M12 17.27 18.18 21l-1.64-7.03L22 9.24l-7.19-.61L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21z' : 'm22 9.24-7.19-.62L12 2 9.19 8.63 2 9.24l5.46 4.73L5.82 21 12 17.27 18.18 21l-1.63-7.03L22 9.24zM12 15.4l-3.76 2.27 1-4.28-3.32-2.88 4.38-.38L12 6.1l1.71 4.04 4.38.38-3.32 2.88 1 4.28L12 15.4z'}"/></svg>`;
// The star next to a person: people to contact next. Saves right away.
const star = (p) => (p.kind === 'person' && p.id ? `<button class="star ${p.starred ? 'on' : ''}" data-star="${p.id}" aria-pressed="${!!p.starred}" aria-label="Star ${esc(p.name)}" title="Star to contact next">${starIcon(p.starred)}</button>` : '');
function bindStars(el, ctx, after) {
  el.querySelectorAll('[data-star]').forEach((b) => { b.onclick = async (e) => {
    e.stopPropagation(); // otherwise the row opens the person's page
    const id = Number(b.dataset.star); const p = ctx.state.partners.find((x) => x.id === id); const on = !p.starred;
    const set = (v) => { p.starred = v; if (ctx.state.partner && ctx.state.partner.id === id) ctx.state.partner.starred = v; b.classList.toggle('on', v); b.innerHTML = starIcon(v); b.setAttribute('aria-pressed', v); if (after) after(); };
    set(on); try { await ctx.api('/partners/' + id + '/star', { on }); } catch (e) { set(!on); toast(e.message); }
  }; });
}

// ---------------- what we've made ----------------
// Each order line reads "25 x Ginger T-Shirt (S 8, M 12, L 5)". The same item from the same manufacturer is added up.
export function madeItems(makers) {
  const items = new Map();
  for (const p of makers) {
    const orders = (p.orders || []).filter((o) => o.stage !== 'Cancelled');
    // With no orders on file, samples that arrived still count.
    const arrived = orders.length ? [] : (p.samples || []).filter((s) => ['Received', 'Approved'].includes(s.stage)).map((s) => ({ date: s.date, type: 'Sample', items: s.item, cost: s.cost }));
    for (const o of [...orders, ...arrived]) {
      const lines = String(o.items || '').split('\n').map((x) => x.trim()).filter(Boolean);
      for (const text of lines) {
        const [, n, name, sizes] = text.match(/^(\d+)\s*x\s+(.+?)(?:\s*\(([^()]*)\))?$/i) || [, lines.length === 1 ? o.qty : 0, text, ''];
        const type = o.type || 'Type not set'; const key = [p.id, type, name.toLowerCase()].join('|');
        const it = items.get(key) || { p, name, type, pieces: 0, sizes: new Map(), orders: [] };
        it.pieces += Number(n) || 0;
        for (const s of (sizes || '').split(',')) { const [, size, q] = s.trim().match(/^(.+?)\s+(\d+)$/) || []; if (size) it.sizes.set(size, (it.sizes.get(size) || 0) + Number(q)); }
        it.orders.push(o); items.set(key, it);
      }
    }
  }
  return [...items.values()].map((it) => ({ ...it, last: it.orders.map((o) => o.date || '').sort().pop() || '' })).sort((a, b) => b.last.localeCompare(a.last) || a.name.localeCompare(b.name));
}
const SIZE_ORDER = ['XS', 'S', 'M', 'L', 'XL', 'XXL'];
const sizeList = (sizes) => [...sizes].sort(([a], [b]) => (SIZE_ORDER.indexOf(a) - SIZE_ORDER.indexOf(b)) || a.localeCompare(b, 'en', { numeric: true })).map(([s, n]) => s + ' × ' + n).join(', ');
const makerTabs = (on, n) => `<div class="chips views"><a href="#/makers" class="${on === 'list' ? 'on' : ''}" ${on === 'list' ? 'aria-current="page"' : ''}>Manufacturers</a><a href="#/makers/made" class="${on === 'made' ? 'on' : ''}" ${on === 'made' ? 'aria-current="page"' : ''}>What we’ve made <span>${n}</span></a></div>`;
const madeFilter = { q: '', type: '', maker: '' };
function madeView(m, ctx) {
  const all = madeItems(ctx.state.partners.filter((p) => p.kind === 'maker')); const f = madeFilter;
  const makers = [...new Map(all.map((it) => [String(it.p.id), it.p.name]))].sort((a, b) => a[1].localeCompare(b[1]));
  m.innerHTML = `<div class="head"><h1>Manufacturers</h1></div>${makerTabs('made', all.length)}
  <div class="filters"><div class="search"><input id="w-q" type="search" placeholder="Search item, color, size, order # or manufacturer" value="${esc(f.q)}" aria-label="Search what we’ve made"></div>
    <select id="w-maker" aria-label="Manufacturer"><option value="">All manufacturers</option>${makers.map(([id, n]) => `<option value="${id}" ${f.maker === id ? 'selected' : ''}>${esc(n)}</option>`).join('')}</select></div>
  <div id="p-chips"></div><p class="muted" id="w-count" aria-live="polite"></p>
  <div class="card list"><table><thead><tr><th>Item</th><th>Manufacturer</th><th>Orders</th><th>Pieces</th></tr></thead><tbody id="w-rows"></tbody></table></div>`;
  const $ = (s) => m.querySelector(s);
  const hit = (it, anyType) => {
    const text = [it.name, it.type, it.p.name, it.p.region, ...it.sizes.keys(), ...it.orders.flatMap((o) => [o.number, o.date, o.note])].join(' ').toLowerCase();
    return (anyType || !f.type || it.type === f.type) && (!f.maker || String(it.p.id) === f.maker) && f.q.toLowerCase().split(/\s+/).every((w) => text.includes(w));
  };
  const draw = () => {
    const list = all.filter((it) => hit(it)); const pool = all.filter((it) => hit(it, true)); const types = [...new Set([...ORDER_TYPES, ...all.map((it) => it.type)])];
    $('#p-chips').innerHTML = chips('type', [['', 'All', pool.length], ...types.map((t) => [t, t, pool.filter((it) => it.type === t).length]).filter(([t, , n]) => n || f.type === t)], f.type);
    m.querySelectorAll('[data-type]').forEach((b) => { b.onclick = () => { f.type = b.dataset.type; draw(); }; });
    const pieces = list.filter((it) => it.type === 'Production').reduce((n, it) => n + it.pieces, 0);
    $('#w-count').innerHTML = `${list.length} ${list.length === 1 ? 'item' : 'items'}${pieces ? ` · ${pieces} pieces produced` : ''}${f.q || f.type || f.maker ? ' · <button class="linkish" id="w-clear">Clear filters</button>' : ''}`;
    if ($('#w-clear')) $('#w-clear').onclick = () => { Object.assign(f, { q: '', type: '', maker: '' }); ctx.render(); };
    $('#w-rows').innerHTML = list.map((it) => `<tr data-id="${it.p.id}"><td><b>${esc(it.name)}</b>${it.sizes.size ? `<div class="muted">${esc(sizeList(it.sizes))}</div>` : ''}</td>
      <td><a href="${entryLink(it.p)}">${esc(it.p.name)}</a></td>
      <td class="wide">${newest(it.orders).map((o) => `<div>${esc(o.date ? when(o.date) : 'No date')} <span class="muted">${esc([o.number && '#' + o.number, o.stage].filter(Boolean).join(' · '))}</span></div>`).join('')}</td>
      <td>${it.pieces ? `<b>${it.pieces}</b> ` : ''}<span class="pill tone ${{ Production: 'green', Sample: 'purple' }[it.type] || 'grey'}">${esc(it.type)}</span></td></tr>`).join('') || `<tr><td colspan="4" class="muted">${all.length ? 'Nothing matches. Try fewer words.' : 'Nothing here yet. Add orders on a manufacturer’s page.'}</td></tr>`;
    m.querySelectorAll('#w-rows [data-id]').forEach((n) => { n.onclick = (e) => { if (!e.target.closest('a,button')) location.hash = '#/makers/' + n.dataset.id; }; });
  };
  draw();
  $('#w-q').oninput = (e) => { f.q = e.target.value; draw(); };
  $('#w-maker').onchange = (e) => { f.maker = e.target.value; draw(); };
}

// ---------------- a list ----------------
export function partnerView(m, kind, ctx) {
  const L = LISTS[kind];
  if (ctx.state.partner) return editor(m, kind, L, ctx);
  if (kind === 'maker' && ctx.state.entry === 'made') return madeView(m, ctx);
  const all = ctx.state.partners.filter((p) => p.kind === kind);
  const f = filters[kind]; f.q ||= ''; f.status ||= ''; f.sort ||= L.sort;
  // The date that matters most: something due today, else the earliest.
  const nextDate = (p) => (closed(p) ? '' : [p.follow_up_on, ...openActions(p).map((a) => a.due)].filter(Boolean).sort((a, b) => urgency(a) - urgency(b) || a.localeCompare(b))[0]);
  const lastTalk = (p) => {
    const c = newest(p.comms)[0]; const next = openActions(p)[0]; let text;
    if (c) text = `<b>${esc(when(c.date) || 'No date')}</b> ${esc(c.who)}<div class="muted">${esc(short(c.summary, 130))}</div>`;
    else if (kind === 'person') text = `<div class="muted">${latest(p, 'delivered_on') ? 'Delivered ' + esc(whenIn(latest(p, 'delivered_on'))) : (p.sends || []).length ? (latest(p, 'sent_on') ? 'Sent ' + esc(whenIn(latest(p, 'sent_on'))) + ': ' : ['sent', 'delivered', 'posted'].includes(p.status) ? 'Sent: ' : 'Set aside: ') + esc(short(p.sends[0].items, 80)) : 'Nothing noted yet'}</div>`;
    else if (kind === 'stockist') text = p.sent_on ? `<div class="muted">Emailed ${esc(whenIn(p.sent_on))}, no reply noted</div>${unsend(p)}` : `<div class="muted">Not emailed yet</div><button class="b ghost sm" data-emailed="${p.id}">Mark emailed today</button>`;
    else text = `<div class="muted">${p.contacted_on ? 'Contacted ' + esc(whenIn(p.contacted_on)) + ', no reply noted' : 'Nothing noted yet'}</div>`;
    return text + (next ? `<div class="next">Next: ${esc(short(next.task, 90))}${next.due ? ` <span class="muted">(${esc(whenIn(next.due))})</span>` : ''}</div>` : '');
  };
  const row = (p) => `<tr data-id="${p.id}"><td>${star(p)}<a href="${entryLink(p)}"><b>${esc(p.name)}</b></a><div class="muted">${esc(short(L.sub(p), 90))}</div>${kind === 'person' && p.instagram ? `<a class="ig only-sm" href="https://www.instagram.com/${encodeURIComponent(handle(p.instagram))}/" target="_blank" rel="noopener noreferrer">@${esc(handle(p.instagram))}</a>` : ''}${p.activity ? `<div class="muted">${esc(p.activity)}</div>` : ''}${kind === 'maker' && (p.orders || []).length ? `<div class="madeof">Ordered: ${esc(short([...new Set(madeItems([p]).filter((x) => x.type !== 'Labels / trims').map((x) => x.name))].join(', '), 110))}</div>` : ''}</td>
    <td class="hide-sm">${kind === 'person' ? (p.instagram ? `<a class="ig" href="https://www.instagram.com/${encodeURIComponent(handle(p.instagram))}/" target="_blank" rel="noopener noreferrer" title="Open on Instagram">@${esc(handle(p.instagram))}</a>` : '') : esc(p.contact)}<div class="muted">${esc(p.email)}</div></td>
    ${kind === 'person' ? `<td class="wide text" data-label="What they create">${esc(p.content)}</td><td class="wide text" data-label="Why connect">${esc(p.why)}</td>` : ''}
    <td class="wide">${lastTalk(p)}</td>
    <td>${pill(p)}${urgency(nextDate(p)) < 2 ? ` <span class="pill unmatched">${urgency(nextDate(p)) ? 'Overdue' : 'Due today'}</span>` : ''}</td></tr>`;
  const facets = FACETS[kind].map(([key, label, get]) => ({ key, label, get, values: [...new Set(all.flatMap(get))].sort((a, b) => a.localeCompare(b)) })).filter((x) => x.values.length > 1);
  const matches = (p, anyStatus) => {
    const text = (words(p) + ' ' + L.status[p.status]).toLowerCase();
    return (anyStatus || !f.status || p.status === f.status) && (anyStatus === 'all' || !f.star || p.starred) && (!f.contacted || CONTACTED[f.contacted][1](sinceContact(p))) && facets.every((x) => !f[x.key] || x.get(p).includes(f[x.key]))
      && f.q.toLowerCase().split(/\s+/).every((w) => text.includes(w));
  };
  const recent = (a, b) => lastContact(b).localeCompare(lastContact(a)) || lastActive(b).localeCompare(lastActive(a));
  const order = { name: () => 0, recent, next: (a, b) => urgency(nextDate(a)) - urgency(nextDate(b)) || (nextDate(a) || '9999').localeCompare(nextDate(b) || '9999') || (kind === 'maker' ? recent(a, b) : 0) };
  const shown = () => all.filter((p) => matches(p)).sort((a, b) => order[f.sort](a, b) || a.name.localeCompare(b.name));
  const todo = todoList(all); const late = todo.filter((t) => t.due && daysAway(t.due) <= 0).length;
  const orders = kind === 'stockist' ? all.reduce((n, p) => n + total(p), 0) : 0;
  m.innerHTML = `<div class="head"><h1>${L.title}</h1><div class="row"><button class="b ghost" id="p-csv">Download list</button><button class="b" id="p-new">Add ${L.one}</button></div></div>
  ${kind === 'maker' ? makerTabs('list', madeItems(all).length) : ''}<div id="p-chips"></div>
  <div class="filters"><div class="search"><input id="p-q" type="search" placeholder="Search name, place or any key word" value="${esc(f.q)}" aria-label="Search ${L.title}"></div>
    ${facets.map((x) => `<select data-facet="${x.key}" aria-label="${x.label}"><option value="">${x.label}</option>${x.values.map((v) => `<option value="${esc(v)}" ${f[x.key] === v ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>`).join('')}
    <select id="p-contacted" aria-label="Last contact"><option value="">Any last contact</option>${Object.entries(CONTACTED).map(([k, [l]]) => `<option value="${k}" ${f.contacted === k ? 'selected' : ''}>${k === 'never' ? l : 'Contact: ' + l.toLowerCase()}</option>`).join('')}</select>
    <select id="p-sort" aria-label="Sort by">${[['next', 'Sort: due first'], ['recent', 'Sort: recent contact'], ['name', 'Sort: name']].map(([k, l]) => `<option value="${k}" ${f.sort === k ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
  <p class="muted" id="p-count" aria-live="polite"></p>
  ${todo.length ? `<details class="card fold" ${ctx.state.todoOpen ? 'open' : ''} id="p-todo"><summary><b>To do</b> <span class="muted">${todo.length} open${late ? ` · <span class="late">${late} due</span>` : ''}</span></summary>${todo.map(todoRow).join('')}</details>` : ''}
  ${orders ? `<p class="muted">Wholesale orders so far: <b>${usd(orders)}</b></p>` : ''}
  <div class="card list ${kind === 'person' ? 'people' : ''}"><table><thead><tr><th>Name</th><th class="hide-sm">${kind === 'person' ? 'Instagram' : 'Contact'}</th>${kind === 'person' ? '<th>What they create</th><th>Why connect</th>' : ''}<th>Last discussion</th><th>Status</th></tr></thead><tbody id="p-rows"></tbody></table></div>`;
  const $ = (s) => m.querySelector(s);
  const draw = () => {
    const list = shown(); const pool = all.filter((p) => matches(p, true));
    $('#p-chips').innerHTML = chips('st', [['', 'All', pool.length], ...Object.entries(L.status).map(([k, l]) => [k, l, pool.filter((p) => p.status === k).length, TONE[k]]).filter(([k, , n]) => n || f.status === k)], f.status);
    if (kind === 'person') {
      const n = all.filter((p) => p.starred && matches(p, 'all')).length;
      $('#p-chips .chips').insertAdjacentHTML('beforeend', `<button data-starred class="${f.star ? 'on' : ''}" aria-pressed="${!!f.star}">${starIcon(true)}Starred <span>${n}</span></button>`);
      $('[data-starred]').onclick = () => { f.star = !f.star; draw(); };
    }
    m.querySelectorAll('[data-st]').forEach((b) => { b.onclick = () => { f.status = b.dataset.st; draw(); }; });
    $('#p-rows').innerHTML = list.map(row).join('') || `<tr><td colspan="6" class="muted">${all.length ? 'Nothing matches these filters.' : `Nothing here yet. Use “Add ${L.one}” to start.`}</td></tr>`;
    const filtered = f.q || f.status || f.star || f.contacted || facets.some((x) => f[x.key]);
    $('#p-count').innerHTML = `Showing ${list.length} of ${all.length}${filtered ? ' · <button class="linkish" id="p-clear">Clear filters</button>' : ''}`;
    if (filtered) $('#p-clear').onclick = () => { filters[kind] = { sort: f.sort }; ctx.render(); };
    m.querySelectorAll('#p-rows [data-id]').forEach((n) => { n.onclick = (e) => { if (!e.target.closest('a,button')) location.hash = '#/' + L.tab + '/' + n.dataset.id; }; });
    bindEmailed(m, ctx);
    bindStars($('#p-rows'), ctx, () => { if (f.star) draw(); else $('[data-starred] span').textContent = all.filter((p) => p.starred && matches(p, 'all')).length; });
  };
  draw(); bindTodos(m, ctx);
  if ($('#p-todo')) $('#p-todo').ontoggle = (e) => { ctx.state.todoOpen = e.target.open; };
  m.querySelectorAll('[data-facet]').forEach((s) => { s.onchange = () => { f[s.dataset.facet] = s.value; draw(); }; });
  $('#p-contacted').onchange = (e) => { f.contacted = e.target.value; draw(); };
  $('#p-sort').onchange = (e) => { f.sort = e.target.value; draw(); };
  $('#p-q').oninput = (e) => { f.q = e.target.value; draw(); };
  $('#p-new').onclick = () => { location.hash = '#/' + L.tab + '/new'; };
  $('#p-csv').onclick = () => download(L, shown());
}

function download(L, items) {
  // A leading = + - @ would be run as a formula by spreadsheet apps, so those cells get a quote mark.
  const cell = (v) => { let s = String(v == null ? '' : v); if (/^[=+\-@]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'; };
  const rows = items.map((p) => L.csv.map((k) => cell(k === 'starred' ? (p.starred ? 'Yes' : '') : k === 'status' ? L.status[p.status] : k === 'order_count' ? (p.orders || []).length : k === 'order_total' ? usd(total(p)) : k === 'shipments' ? shipments(p) : p[k])).join(','));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff' + [L.csv.join(','), ...rows].join('\r\n')], { type: 'text/csv' }));
  a.download = 'bloomprint-' + L.title.toLowerCase().replace(/[^a-z]+/g, '-') + '.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---------------- one entry ----------------
// Opens an entry from the address bar: a number, or "new".
export function openEntry(kind, id, partners) {
  if (id === 'new') return { kind, name: '', status: Object.keys(LISTS[kind].status)[0] };
  const p = partners.find((x) => x.kind === kind && x.id === Number(id)); if (!p) return null;
  const c = structuredClone(p); c.comms = newest(c.comms);
  if (c.actions) c.actions.sort((a, b) => !!a.done - !!b.done || (a.due || '9999').localeCompare(b.due || '9999'));
  return c;
}
function editor(m, kind, L, ctx) {
  const { state, api } = ctx; const p = state.partner;
  const control = (attr, type, value, options) => {
    if (type === 'area') return `<textarea ${attr}>${esc(value)}</textarea>`;
    if (type === 'select') return `<select ${attr}>${[...new Set(['', ...options, value || ''])].map((o) => `<option value="${esc(o)}" ${o === (value || '') ? 'selected' : ''}>${esc(o || '—')}</option>`).join('')}</select>`;
    if (type === 'pick') { const id = attr.replace(/\W/g, '') + '-list'; return `<input ${attr} list="${id}" value="${esc(value || '')}"><datalist id="${id}">${options.map((o) => `<option value="${esc(o)}">`).join('')}</datalist>`; }
    if (type === 'check') return `<input type="checkbox" ${attr} ${value ? 'checked' : ''}>`;
    if (type === 'money') return `<input ${attr} inputmode="decimal" value="${value ? (value / 100).toFixed(2) : ''}">`;
    return `<input ${attr} type="${type || 'text'}" value="${esc(value || '')}">`;
  };
  const field = (attr, [, label, type, options], value) => `<div${type === 'area' ? ' style="grid-column:1/-1"' : ''}><label>${label}${control(attr, type, value, options)}</label></div>`;
  const line = (r, sum) => { const [d, main, side] = sum(r); return `<span class="d">${/^\d{4}-/.test(d || '') ? esc(when(d)) : esc(d || '')}</span><span class="t">${esc(main) || '<i>Empty. Click to fill in.</i>'}</span><span class="s">${esc(side || '')}</span>`; };
  const summary = (log, r, sum) => { if (log === 'actions' && r.task) return `<span class="d tick"><input type="checkbox" data-done="${p.id}" data-task="${esc(r.task)}" data-due="${esc(r.due || '')}" ${r.done ? 'checked' : ''} aria-label="Done: ${esc(r.task)}"><span class="${!r.done && r.due && daysAway(r.due) < 0 ? 'late' : ''}">${esc(sum(r)[0])}</span></span>${line(r, sum).replace(/^<span class="d">.*?<\/span>/, '')}`; if (log !== 'comms') return line(r, sum); return `<span class="d">${esc(when(r.date) || 'No date')}</span><span class="t">${r.who ? `<b>${esc(r.who)}</b> ` : ''}${esc(r.summary) || (r.who ? '' : '<i>Empty. Click to fill in.</i>')}</span><span class="s"></span>`; };
  const section = ([log, title, addLabel, columns, sum]) => { const rows = p[log] || []; const made = kind === 'maker' && log === 'orders' && rows.length;
    return `<section class="card"><div class="head"><h2>${title}${rows.length ? ` <span class="muted">${rows.length}</span>` : ''}</h2><button class="b ghost sm" data-add="${log}">${addLabel}</button></div>${made ? '<p class="muted" style="margin:0 0 6px"><a href="#/makers/made">Search everything we’ve made</a></p>' : ''}
    ${rows.map((r, i) => `<details class="log ${r.done ? 'done' : ''}" data-log="${log}" data-i="${i}" ${r._open ? 'open' : ''}><summary>${summary(log, r, sum)}</summary><div class="grid">${columns.map((c) => field(`data-col="${c[0]}"`, c, r[c[0]])).join('')}</div><button class="linkish late" data-rm>Remove</button></details>`).join('') || ''}</section>`; };
  const facts = [p.contact, p.phone && `<a href="tel:${esc(p.phone.replace(/[^+\d]/g, ''))}">${esc(p.phone)}</a>`, p.email && `<a href="mailto:${esc(p.email)}">${esc(p.email)}</a>`, p.website && `<a href="${esc(link(p.website))}" target="_blank" rel="noopener noreferrer">Website</a>`, p.instagram && `<a href="https://www.instagram.com/${encodeURIComponent(handle(p.instagram))}/" target="_blank" rel="noopener noreferrer">@${esc(handle(p.instagram))}</a>`].map((x, i) => (x && i === 0 ? esc(x) : x)).filter(Boolean);
  const keys = (kind === 'maker' ? [['activity', 'Right now'], ['moq', 'Minimum order'], ['unit_price', 'Unit price'], ['sample_cost', 'Sample cost'], ['lead_time', 'Lead time']] : kind === 'person' ? [['audience_on', 'Followers checked'], ['content', 'What they create'], ['why', 'Why connect'], ['height', 'Height'], ['size', 'Usual size'], ...SIZES.map(([k, l]) => [k, l.replace(/ \(.*/, '')]), ['stylist', 'Stylist'], ['address', 'Mailing address']] : [['sent_on', 'Email sent'], ['replied_on', 'They replied']]).concat([['follow_up_on', 'Follow up'], ['notes', 'Notes']]).filter(([k]) => p[k]);
  m.innerHTML = `<a class="crumb" href="#/${L.tab}">← ${L.title}</a>
  <div class="head"><div><h1>${star(p)}${p.id ? esc(p.name) : 'New ' + L.one}</h1><div class="muted">${esc(short(L.sub(p), 160))}</div></div>
    <div class="row">${p.id ? '<button class="b ghost" id="p-edit">Edit details</button>' : ''}<label class="inline">Status <select id="f-status">${Object.entries(L.status).map(([k, l]) => `<option value="${k}" ${p.status === k ? 'selected' : ''}>${l}</option>`).join('')}</select></label></div></div>
  ${facts.length ? `<p class="facts">${facts.join('<i>·</i>')}</p>` : ''}
  ${keys.length && p.id ? `<dl class="card keys">${keys.map(([k, l]) => `<div${['notes', 'content', 'why'].includes(k) ? ' class="wide"' : ''}><dt>${l}</dt><dd>${esc(/_on$/.test(k) ? when(p[k]) : p[k])}${k === 'sent_on' ? '<br>' + unsend(p) : ''}</dd></div>`).join('')}</dl>` : ''}
  <details class="card fold" id="p-details" ${!p.id || state.detailsOpen ? 'open' : ''}><summary><b>${p.id ? 'Edit contact and details' : 'Details'}</b></summary><div class="grid"><div><label>Name<input id="f-name" value="${esc(p.name)}"></label></div>${L.fields.map((f) => field(`id="f-${f[0]}"`, f, p[f[0]])).join('')}</div>
    ${p.id ? '<button class="b warn" id="p-del" style="margin-top:14px">Delete this entry</button>' : ''}</details>
  ${p.id ? `<section class="card quick"><h2>Log an update</h2><textarea id="q-text" placeholder="What happened? e.g. Called them, samples ship Friday" aria-label="What happened"></textarea>
    <div class="grid"><label>With<input id="q-who" value="${esc(p.contact)}"></label><label>Date<input id="q-date" type="date" value="${today()}"></label><label>Next step (optional)<input id="q-next" placeholder="e.g. Send sizes"></label><label>Next step due<input id="q-due" type="date"></label></div>
    <button class="b" id="q-save">Save update</button></section>` : ''}
  ${p.id ? L.logs.map(section).join('') : ''}
  <div class="savebar" ${p.id ? '' : 'data-always="1"'}><span>${p.id ? 'You have unsaved changes' : ''}</span>${p.id ? '<button class="b ghost" id="p-undo">Discard</button>' : ''}<button class="b" id="p-save">Save</button></div>`;
  const $ = (s) => m.querySelector(s);
  // Copy what is typed back into the entry, so adding or removing a row never loses anything.
  const read = () => {
    p.name = $('#f-name').value; p.status = $('#f-status').value;
    L.fields.forEach(([k]) => { p[k] = $('#f-' + k).value; });
    if (p.id) L.logs.forEach(([log, , , columns]) => {
      p[log] = [...m.querySelectorAll(`[data-log="${log}"]`)].map((el) => Object.fromEntries([['_open', el.open], ...columns.map(([c, , type]) => {
        const input = el.querySelector(`[data-col="${c}"]`);
        return [c, type === 'check' ? input.checked : type === 'money' ? dollarsToCents(input.value) : input.value];
      })]));
    });
  };
  // A half-typed update must survive when a row is added or removed below it.
  const redraw = (fn) => { const keep = ['q-text', 'q-who', 'q-date', 'q-next', 'q-due'].map((id) => [id, $('#' + id) && $('#' + id).value]); read(); fn(); state.dirty = true; ctx.render(); keep.forEach(([id, v]) => { const el = m.querySelector('#' + id); if (el) el.value = v; }); };
  const save = async (msg) => { const r = await api('/partners', { kind, item: p }); state.dirty = false; state.detailsOpen = false; state.partner = null; toast(msg); if (p.id) await ctx.reload(); else location.hash = '#/' + L.tab + '/' + r.id; };
  // Text left in the "Log an update" box is saved too, so pressing either button never loses it.
  const takeNote = () => {
    if (!p.id) return false; const text = $('#q-text').value.trim(); const next = $('#q-next').value.trim(); if (!text && !next) return false;
    if (text) p.comms = [{ date: $('#q-date').value || today(), who: $('#q-who').value, summary: text }, ...(p.comms || [])];
    if (next) p.actions = [...(p.actions || []), { task: next, owner: 'Jaire', due: $('#q-due').value, done: false }];
    return true;
  };
  bindTodos(m, ctx); bindEmailed(m, ctx); bindStars(m, ctx);
  $('#p-details').ontoggle = (e) => { if (p.id) state.detailsOpen = e.target.open; };
  $('#p-save').onclick = run(async () => { read(); takeNote(); await save('Saved'); });
  if (p.id) {
    $('#p-edit').onclick = () => { const d = $('#p-details'); d.open = true; d.scrollIntoView({ behavior: 'smooth', block: 'start' }); $('#f-name').focus({ preventScroll: true }); };
    $('#q-save').onclick = run(async () => { read(); if (!takeNote()) throw new Error('Type what happened, or a next step.'); await save('Update saved'); });
    $('#p-undo').onclick = () => { state.dirty = false; state.partner = null; ctx.reopen(); };
    $('#p-del').onclick = run(async () => { if (!confirm('Delete ' + p.name + '? This cannot be undone.')) return; await api('/partners/' + p.id, undefined, 'DELETE'); state.dirty = false; location.hash = '#/' + L.tab; });
  }
  m.querySelectorAll('[data-add]').forEach((b) => { b.onclick = () => redraw(() => { const log = b.dataset.add; const has = L.logs.find((l) => l[0] === log)[3].some(([c]) => c === 'date'); p[log] = [{ _open: true, ...(has ? { date: today() } : {}) }, ...(p[log] || [])]; }); });
  m.querySelectorAll('[data-rm]').forEach((a) => { a.onclick = () => redraw(() => { const el = a.closest('[data-log]'); p[el.dataset.log].splice(Number(el.dataset.i), 1); }); });
}
