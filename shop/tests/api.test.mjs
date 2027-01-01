// End-to-end run of the API against an in-memory database: place an order, receive the
// Zelle alert, see it paid, and walk it through the admin portal.
import test from 'node:test';
import assert from 'node:assert/strict';
import { makeDB } from './d1-shim.mjs';
import { onRequest } from '../api.js';

const DB = makeDB(['db/schema.sql', 'db/seed.sql']);
const sent = [];
const env = { DB, ADMIN_PASSWORD: 'pw', SESSION_SECRET: 's3cret', ZELLE_INGEST_SECRET: 'ingest', RESEND_API_KEY: 'x', MAIL_FROM: 'shop@bloomprint.org', SEND_ORDER_EMAILS: 'true' };
globalThis.fetch = async (url, init) => { if (String(url).includes('resend')) { sent.push(JSON.parse(init.body)); return new Response('{"id":"1"}'); } throw new Error('unexpected fetch ' + url); };

let jar = {};
async function call(method, path, body, headers = {}) {
  const h = Object.assign({ cookie: Object.entries(jar).map(([k, v]) => k + '=' + v).join('; ') }, headers);
  if (body) h['content-type'] = 'application/json';
  const res = await onRequest({ request: new Request('https://bloomprint.org/shop/api' + path, { method, headers: h, body: body ? JSON.stringify(body) : undefined }), env });
  const sc = res.headers.get('set-cookie');
  if (sc) { const [kv] = sc.split(';'); const [k, v] = kv.split('='); if (v) jar[k] = decodeURIComponent(v); else delete jar[k]; }
  const text = await res.text();
  let j; try { j = JSON.parse(text); } catch (e) { j = text; }
  return { status: res.status, body: j };
}

test('catalog and settings load from the database', async () => {
  const p = await call('GET', '/products');
  assert.equal(p.status, 200);
  assert.ok(p.body.products.length >= 8);
  assert.equal(p.body.products[0].key, 'angel-move');
  const c = await call('GET', '/config');
  assert.equal(c.body.points.w_per_dollar, 20);
  assert.equal(c.body.ship_from, undefined, 'private settings stay private');
  const ct = await call('GET', '/content');
  assert.equal(ct.body.handles.length, 0);
});

test('checkout is closed until a Zelle email or phone is set', async () => {
  const r = await call('POST', '/orders', { items: [{ product: 'got-clamped', size: 'M', qty: 1 }], customer: { email: 'early@example.com', name: 'Early Bird' }, delivery: { method: 'pickup' } });
  assert.equal(r.status, 403);
  assert.match(r.body.error, /opens soon/);
  DB.prepare("UPDATE settings SET value = ? WHERE key = 'zelle'").bind(JSON.stringify({ name: 'BloomPrint', handle: 'pay@example.com' })).run();
  assert.equal((await call('GET', '/config')).body.zelle.handle, 'pay@example.com');
});

let order;
test('guest places an order, Zelle alert marks it paid', async () => {
  const r = await call('POST', '/orders', { items: [{ product: 'got-clamped', size: 'M', qty: 1 }], customer: { email: 'guest@example.com', name: 'Jordan Smith' }, delivery: { method: 'ship', line1: '1 Main St', city: 'Brooklyn', state: 'ny', zip: '11216' } });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  order = r.body.order;
  assert.match(order.code, /^BLM-\d+$/);
  assert.equal(order.total_cents, 6800);
  assert.equal(order.status, 'awaiting_payment');
  assert.ok(sent.some((m) => m.subject.includes(order.code)), 'order email sent');

  const bad = await call('GET', '/orders/' + order.code + '?t=wrong');
  assert.equal(bad.status, 404);

  const noSecret = await call('POST', '/zelle/ingest', { raw: 'x' });
  assert.equal(noSecret.status, 401);

  const raw = `You received money with Zelle\nJordan Smith sent you money\nAmount\n$68.00\nSent on\nDec 20, 2026\nTransaction number\n555\nMemo\n${order.code.toLowerCase()}`;
  const ing = await call('POST', '/zelle/ingest', { raw }, { 'x-ingest-secret': 'ingest' });
  assert.equal(ing.body.status, 'matched', JSON.stringify(ing.body));
  const again = await call('POST', '/zelle/ingest', { raw }, { 'x-ingest-secret': 'ingest' });
  assert.equal(again.body.status, 'duplicate');

  const got = await call('GET', '/orders/' + order.code + '?t=' + order.token);
  assert.equal(got.body.order.status, 'paid');
});

test('wrong amount goes to the needs-a-look list, admin matches it', async () => {
  const r = await call('POST', '/orders', { items: [{ product: 'angel-move', size: 'S', qty: 1 }], customer: { email: 'b@example.com', name: 'Ann Lee' }, delivery: { method: 'pickup' } });
  const o = r.body.order;
  assert.equal(o.total_cents, 6000);
  const ing = await call('POST', '/zelle/ingest', { raw: `Zelle\nAnn Lee sent you money\nAmount\n$50.00\nTransaction number\n777\nMemo\n${o.code}` }, { 'x-ingest-secret': 'ingest' });
  assert.equal(ing.body.status, 'unmatched');

  assert.equal((await call('GET', '/admin/payments')).status, 401, 'admin needs sign-in');
  assert.equal((await call('POST', '/admin/login', { password: 'nope' })).status, 401);
  assert.equal((await call('POST', '/admin/login', { password: 'pw' })).status, 200);
  const sum = await call('GET', '/admin/summary');
  assert.equal(sum.body.unmatched, 1);
  const pays = await call('GET', '/admin/payments');
  const p = pays.body.payments.find((x) => x.status === 'unmatched');
  assert.equal((await call('POST', '/admin/payments/' + p.id + '/match', { order_code: o.code })).status, 200);
  const list = await call('GET', '/admin/orders?status=paid');
  assert.equal(list.body.orders.length, 2);
  assert.equal((await call('POST', '/admin/orders/' + o.code + '/status', { status: 'ready_for_pickup' })).status, 200);
  assert.ok(sent.some((m) => m.subject.includes('ready for pickup')));
  assert.equal((await call('POST', '/admin/orders/' + order.code + '/status', { status: 'shipped', tracking_number: '1Z999' })).status, 200);
  const g = await call('GET', '/orders/' + order.code + '?t=' + order.token);
  assert.equal(g.body.order.tracking_number, '1Z999');
});

test('sign in with a code, get bonus, spend points, earn points when paid', async () => {
  jar = {};
  assert.equal((await call('POST', '/auth/request', { email: 'Member@Example.com' })).status, 200);
  const code = sent.at(-1).subject.match(/(\d{6})/)[1];
  assert.equal((await call('POST', '/auth/verify', { email: 'member@example.com', code: '000000' === code ? '111111' : '000000' })).status, 400);
  assert.equal((await call('POST', '/auth/verify', { email: 'member@example.com', code })).status, 200);
  let a = await call('GET', '/account');
  assert.equal(a.body.points, 50);
  await call('POST', '/admin/login', { password: 'pw' });
  const cust = (await call('GET', '/admin/customers?q=member')).body.customers[0];
  await call('POST', '/admin/customers/' + cust.id + '/points', { delta: 30, reason: 'test' });
  a = await call('GET', '/account');
  assert.equal(a.body.points, 80);
  const r = await call('POST', '/orders', { items: [{ product: 'basketball-caviar', size: 'L', qty: 1 }], customer: { email: 'member@example.com', name: 'Mem Ber' }, delivery: { method: 'pickup' }, usePoints: true });
  assert.equal(r.status, 200, JSON.stringify(r.body));
  assert.deepEqual([r.body.order.discount_cents, r.body.order.total_cents], [400, 5600]);
  a = await call('GET', '/account');
  assert.equal(a.body.points, 0);
  await call('POST', '/admin/orders/' + r.body.order.code + '/status', { status: 'paid' });
  a = await call('GET', '/account');
  assert.equal(a.body.points, 56);
  assert.equal(a.body.orders.length, 1);
});

test('cannot use points without signing in as that email', async () => {
  jar = {};
  assert.equal((await call('GET', '/account')).body.signedIn, false);
  const r = await call('POST', '/orders', { items: [{ product: 'basketball-caviar', size: 'L', qty: 1 }], customer: { email: 'member@example.com', name: 'X' }, delivery: { method: 'pickup' }, usePoints: true });
  assert.equal(r.status, 400);
});

test('admin edits a product and settings', async () => {
  await call('POST', '/admin/login', { password: 'pw' });
  const prods = (await call('GET', '/admin/products')).body.products;
  const tee = prods.find((p) => p.key === 'got-clamped');
  const r = await call('PUT', '/admin/products/got-clamped', { product: Object.assign({}, tee, { price_cents: 5200, sold_sizes: ['S'] }) });
  assert.equal(r.body.product.price_cents, 5200);
  const s = await call('PUT', '/admin/settings', { zelle: { name: 'BloomPrint', handle: 'pay@bloomprint.org' } });
  assert.equal(s.body.zelle.handle, 'pay@bloomprint.org');
  assert.equal((await call('GET', '/config')).body.zelle.handle, 'pay@bloomprint.org');
  const c = await call('POST', '/admin/content', { type: 'diary', data: { date: '2026-12-20', title: 'Hello', body: 'First entry' } });
  assert.equal(c.status, 200);
  assert.equal((await call('GET', '/content')).body.diary[0].title, 'Hello');
});

test('cross-site posts are blocked', async () => {
  const r = await call('POST', '/subscribe', { email: 'a@b.co' }, { origin: 'https://evil.example' });
  assert.equal(r.status, 403);
});

test('stockists and manufacturers are private and can be managed in admin', async () => {
  jar = {};
  assert.equal((await call('GET', '/admin/partners?kind=stockist')).status, 401);
  assert.equal((await call('POST', '/admin/login', { password: 'pw' })).status, 200);
  const add = await call('POST', '/admin/partners', { kind: 'stockist', items: [{ name: 'Store A', email: 'a@example.com' }, { name: 'Store A' }] });
  assert.equal(add.body.added, 1);
  let list = (await call('GET', '/admin/partners?kind=stockist')).body.items;
  assert.equal(list[0].status, 'draft');
  const item = { ...list[0], status: 'ordering', sent_on: '2026-12-30', notes: 'line 1\nline 2', orders: [{ date: '2027-01-05', items: 'Hoodie M', qty: 4, total_cents: 37000, paid: true }] };
  assert.equal((await call('POST', '/admin/partners', { kind: 'stockist', item })).status, 200);
  list = (await call('GET', '/admin/partners?kind=stockist')).body.items;
  assert.equal(list[0].orders[0].total_cents, 37000);
  assert.equal(list[0].notes, 'line 1\nline 2');
  assert.equal((await call('POST', '/admin/partners', { kind: 'maker', item: { name: 'Mill B', region: 'Japan', makes: 'Denim' } })).status, 200);
  const maker = (await call('GET', '/admin/partners?kind=maker')).body.items[0];
  await call('POST', '/admin/partners', { kind: 'maker', item: { ...maker, actions: [{ task: 'Confirm fabric', done: false, due: '2027-01-02' }], pricing: [{ product: 'Jacket', price: 'JPY 30000' }], orders: [{ date: '2026-07-31', type: 'Production', number: '91010', items: '7 x Hoodie, Olive (M 2, L 4, XXL 1)\n7 x Hoodie, White (M 2, L 4, XL 1)', qty: 14, cost: '€634.40' }], comms: [{ date: '2026-12-01', summary: 'Sent tech pack' }] } });
  const saved = (await call('GET', '/admin/partners?kind=maker')).body.items[0];
  assert.equal(saved.actions[0].task, 'Confirm fabric');
  assert.equal(saved.pricing[0].price, 'JPY 30000');
  assert.equal(saved.samples.length, 0);
  await call('POST', '/admin/partners', { kind: 'person', item: { name: 'Sam', sport: 'Skater', jacket_size: 'L', sweater_size: 'XL', shoe_size: 'US 11', address: '1 Main St\nApt 2', sends: [{ sent_on: '2026-03-06', items: 'Tee M', tracking: '123' }] } });
  const person = (await call('GET', '/admin/partners?kind=person')).body.items[0];
  assert.equal(person.status, 'to_send');
  assert.equal(person.address, '1 Main St\nApt 2');
  assert.equal(person.sends[0].tracking, '123');
  await call('POST', '/admin/partners', { kind: 'person', item: { ...person, instagram: '@Sam.X' } });
  assert.equal((await call('POST', '/admin/partners/followers', { day: '2026-12-29', counts: { 'sam.x': '21.3K', other: 'lots' } })).body.updated, 1);
  const counted = (await call('GET', '/admin/partners?kind=person')).body.items[0];
  assert.deepEqual([counted.audience, counted.audience_on, counted.address, counted.sends.length], ['21.3K', '2026-12-29', '1 Main St\nApt 2', 1]);
  assert.equal(person.sport, 'Skater');
  await call('POST', '/admin/partners/' + person.id + '/star', { on: true });
  const starred = (await call('GET', '/admin/partners?kind=person')).body.items[0];
  assert.deepEqual([starred.starred, starred.sport, starred.updated_at], [true, 'Skater', person.updated_at]);
  await call('POST', '/admin/partners/' + person.id + '/star', { on: false });
  assert.equal((await call('GET', '/admin/partners?kind=person')).body.items[0].starred, undefined);
  assert.deepEqual([person.jacket_size, person.sweater_size, person.shoe_size], ['L', 'XL', 'US 11']);
  assert.equal((await call('POST', '/admin/partners', { kind: 'person', item: { ...person, updated_at: '2020-01-01 00:00:00' } })).status, 409);
  assert.equal((await call('GET', '/admin/partners?kind=all')).body.items.some((p) => p.name === 'Sam'), true);
  assert.equal((await call('GET', '/admin/activity')).body.events.some((e) => e.type === 'order'), true);
  assert.equal((await call('GET', '/admin/notify')).status, 200);
  await call('POST', '/admin/partners', { kind: 'person', item: { ...person, comms: [{ date: '2026-12-29', who: 'Sam', summary: 'Loved it' }] } });
  assert.equal((await call('GET', '/admin/partners?kind=person')).body.items[0].comms[0].summary, 'Loved it');
  assert.equal((await call('GET', '/admin/partners?kind=toString')).status, 400);
  assert.equal((await call('DELETE', '/admin/partners/' + list[0].id)).status, 200);
});
