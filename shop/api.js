// All /shop/api/* requests. Cloudflare Pages runs this as a Pages Function
// (see mobile/functions/shop/api/[[path]].js, which only re-exports it).
// Bindings (set in the Cloudflare dashboard or wrangler.toml):
//   DB            D1 database (required)
//   IMAGES        R2 bucket for photos uploaded in the admin portal (optional)
// Secrets:
//   ADMIN_PASSWORD, SESSION_SECRET, ZELLE_INGEST_SECRET (required)
//   RESEND_API_KEY, MAIL_FROM, MAIL_REPLY_TO, SEND_ORDER_EMAILS, ADMIN_EMAIL (optional, email)
//   SHIPPO_API_KEY (optional, labels)
import { json, bad, parseJSON, EMAIL_RE, normEmail, clean, setCookie, cookies, randomToken, randomDigits, sha256, sign, unsign, same, usd, now } from './lib/util.js';
import { listProducts, getConfig, getContent, customerByEmail, ensureCustomer, giveSignupBonus, addPoints, sessionCustomer, publicOrder, expireOrders, markPaid, nextOrderCode, productRow, DEFAULT_CONFIG } from './lib/store.js';
import { priceOrder } from './lib/pricing.js';
import { parseZelleEmail, matchPayment } from './lib/zelle.js';
import { currencyFor, getRates } from './lib/currency.js';
import { sendMail, mailReady, orderEmailsOn, shippoReady, shippoRates, shippoBuy } from './lib/services.js';

const routes = [];
const on = (method, pattern, handler, opts = {}) => {
  const keys = [];
  const re = new RegExp('^' + pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '/?$');
  routes.push({ method, re, keys, handler, admin: !!opts.admin });
};

export async function onRequest(ctx) {
  const { request, env } = ctx;
  const url = new URL(request.url);
  const path = url.pathname.replace(/^\/shop\/api/, '') || '/';
  if (!env.DB) return bad('The database is not connected yet. See README step 3.', 503);
  for (const r of routes) {
    if (r.method !== request.method) continue;
    const m = path.match(r.re); if (!m) continue;
    const params = {}; r.keys.forEach((k, i) => { params[k] = decodeURIComponent(m[i + 1]); });
    try {
      if (r.admin && !(await isAdmin(request, env))) return bad('Please sign in to the admin portal.', 401);
      if (request.method !== 'GET' && !sameOrigin(request, url) && path !== '/zelle/ingest') return bad('Blocked.', 403);
      let body = {};
      if (request.method !== 'GET' && (request.headers.get('content-type') || '').includes('application/json')) body = await request.json().catch(() => ({}));
      return await r.handler({ request, env, db: env.DB, url, params, body, ctx });
    } catch (e) {
      const status = e.status || 400;
      if (status >= 500) console.error(e);
      return bad(e.message || 'Something went wrong.', status);
    }
  }
  return bad('Not found.', 404);
}

const sameOrigin = (request, url) => { const o = request.headers.get('origin'); return !o || o === url.origin; };
const fail = (msg, status = 400) => { const e = new Error(msg); e.status = status; throw e; };

// ---------- simple rate limit (per IP + action, stored in D1) ----------
async function limit(db, request, action, max, windowSec) {
  const ip = request.headers.get('cf-connecting-ip') || 'local';
  const key = action + ':' + ip;
  const t = now();
  const row = await db.prepare('SELECT count, reset_at FROM rate_limits WHERE key = ?').bind(key).first();
  if (!row || row.reset_at < t) { await db.prepare('INSERT OR REPLACE INTO rate_limits (key, count, reset_at) VALUES (?, 1, ?)').bind(key, t + windowSec).run(); return; }
  if (row.count >= max) fail('Too many tries. Please wait a few minutes and try again.', 429);
  await db.prepare('UPDATE rate_limits SET count = count + 1 WHERE key = ?').bind(key).run();
}

// ======================= storefront =======================
on('GET', '/products', async ({ db }) => json({ products: await listProducts(db) }, 200, { 'cache-control': 'public, max-age=30' }));
on('GET', '/config', async ({ db }) => json(await getConfig(db), 200, { 'cache-control': 'public, max-age=30' }));
// Visitor's display currency (from Cloudflare's country lookup) and current exchange rates.
on('GET', '/locale', async ({ request }) => {
  const country = (request.cf && request.cf.country) || '';
  const { rates, live } = await getRates();
  return json({ country, currency: currencyFor(country), rates, live }, 200, { 'cache-control': 'private, no-store' });
});
on('GET', '/content', async ({ db }) => json(await getContent(db), 200, { 'cache-control': 'public, max-age=30' }));

on('POST', '/subscribe', async ({ db, body, request }) => {
  const email = normEmail(body.email);
  if (!EMAIL_RE.test(email)) fail('Enter a valid email address.');
  await limit(db, request, 'subscribe', 20, 3600);
  await db.prepare('INSERT OR IGNORE INTO subscribers (email, source) VALUES (?, ?)').bind(email, clean(body.source || 'site', 40)).run();
  // The sign-up bonus waits on the customer record; it's usable once they sign in with this email.
  const cfg = await getConfig(db);
  const c = await ensureCustomer(db, email, true);
  await giveSignupBonus(db, c, cfg.points.signup_bonus);
  return json({ ok: true });
});

on('POST', '/notify', async ({ db, body, request }) => {
  const email = normEmail(body.email);
  if (!EMAIL_RE.test(email)) fail('Enter a valid email address.');
  await limit(db, request, 'notify', 30, 3600);
  const p = await db.prepare('SELECT key FROM products WHERE key = ?').bind(clean(body.product, 60)).first();
  if (!p) fail('That product was not found.');
  await db.prepare('INSERT OR IGNORE INTO notify_requests (email, product) VALUES (?, ?)').bind(email, p.key).run();
  return json({ ok: true });
});

// ---- sign in with an emailed 6-digit code ----
on('POST', '/auth/request', async ({ db, env, body, request }) => {
  const email = normEmail(body.email);
  if (!EMAIL_RE.test(email)) fail('Enter a valid email address.');
  if (!mailReady(env)) fail('Sign-in is not switched on yet. Check back soon.', 503);
  await limit(db, request, 'auth', 8, 900);
  const code = randomDigits(6);
  await db.prepare('INSERT OR REPLACE INTO login_codes (email, code_hash, expires_at, attempts) VALUES (?, ?, ?, 0)')
    .bind(email, await sha256(email + ':' + code + ':' + env.SESSION_SECRET), now() + 900).run();
  const c = await ensureCustomer(db, email, body.marketing !== false);
  if (body.marketing === false && c.marketing) await db.prepare('UPDATE customers SET marketing = 0 WHERE id = ?').bind(c.id).run();
  await sendMail(env, {
    to: email, subject: 'Your BloomPrint sign-in code: ' + code,
    text: 'Your BloomPrint sign-in code is ' + code + '. It works for 15 minutes.\n\nIf you did not ask for this, you can ignore this email.',
    html: '<div style="font-family:Helvetica,Arial,sans-serif;font-size:16px;color:#16242E"><p>Your BloomPrint sign-in code is</p><p style="font-size:30px;letter-spacing:6px;font-weight:bold">' + code + '</p><p>It works for 15 minutes. If you did not ask for this, you can ignore this email.</p></div>'
  });
  return json({ ok: true });
});

on('POST', '/auth/verify', async ({ db, env, body }) => {
  const email = normEmail(body.email);
  const code = String(body.code || '').replace(/\D/g, '');
  const row = await db.prepare('SELECT * FROM login_codes WHERE email = ?').bind(email).first();
  if (!row || row.expires_at < now()) fail('That code has expired. Ask for a new one.');
  if (row.attempts >= 5) fail('Too many wrong codes. Ask for a new one.');
  if (!same(row.code_hash, await sha256(email + ':' + code + ':' + env.SESSION_SECRET))) {
    await db.prepare('UPDATE login_codes SET attempts = attempts + 1 WHERE email = ?').bind(email).run();
    fail('That code is not right. Check the email and try again.');
  }
  await db.prepare('DELETE FROM login_codes WHERE email = ?').bind(email).run();
  const c = await ensureCustomer(db, email, true);
  await db.prepare('UPDATE customers SET verified = 1 WHERE id = ?').bind(c.id).run();
  const cfg = await getConfig(db);
  await giveSignupBonus(db, c, cfg.points.signup_bonus);
  const token = randomToken(32);
  const days = 60;
  await db.prepare('INSERT INTO sessions (token_hash, customer_id, expires_at) VALUES (?, ?, ?)').bind(await sha256(token), c.id, now() + days * 86400).run();
  await db.prepare('DELETE FROM sessions WHERE expires_at < ?').bind(now()).run();
  return json({ ok: true }, 200, { 'set-cookie': setCookie('bp_session', token, days * 86400, '/shop') });
});

on('POST', '/auth/logout', async ({ db, request }) => {
  const t = cookies(request).bp_session;
  if (t) await db.prepare('DELETE FROM sessions WHERE token_hash = ?').bind(await sha256(t)).run();
  return json({ ok: true }, 200, { 'set-cookie': setCookie('bp_session', '', 0, '/shop') });
});

on('GET', '/account', async ({ db, request }) => {
  const c = await sessionCustomer(db, request);
  if (!c) return json({ signedIn: false });
  await expireOrders(db);
  const { results } = await db.prepare('SELECT * FROM orders WHERE email = ? ORDER BY id DESC LIMIT 50').bind(c.email).all();
  return json({ signedIn: true, email: c.email, points: c.points, marketing: !!c.marketing, orders: results.map(publicOrder) });
});

// ---- orders ----
on('POST', '/orders', async ({ db, env, body, request }) => {
  if (!(await getConfig(db)).zelle.handle) fail('Online checkout opens soon. Check back shortly.', 403);
  await limit(db, request, 'order', 15, 3600);
  const cust = body.customer || {};
  const email = normEmail(cust.email);
  const name = clean(cust.name, 80);
  if (!EMAIL_RE.test(email)) fail('Enter a valid email address.');
  if (!name) fail('Enter your full name.');
  const d = body.delivery || {};
  const method = d.method === 'pickup' ? 'pickup' : 'ship';
  let address = {};
  if (method === 'ship') {
    address = { line1: clean(d.line1, 120), line2: clean(d.line2, 120), city: clean(d.city, 60), state: clean(d.state, 30).toUpperCase(), zip: clean(d.zip, 10), country: 'US' };
    if (!address.line1 || !address.city || !address.state || !address.zip) fail('Enter your full shipping address.');
    if (!/^\d{5}(-\d{4})?$/.test(address.zip)) fail('Enter a 5-digit ZIP code. We ship within the US for now.');
  }
  const cfg = await getConfig(db);
  const all = await listProducts(db, { includeHidden: true });
  const products = Object.fromEntries(all.map((p) => [p.key, p]));
  const signedIn = await sessionCustomer(db, request);
  const useAccount = signedIn && signedIn.email === email ? signedIn : null;
  if (body.usePoints && !useAccount) fail('Sign in with ' + email + ' to use your points.');
  const q = priceOrder({ items: body.items, products, config: cfg, method, pointsAvailable: useAccount ? useAccount.points : 0, usePoints: !!body.usePoints });
  if (q.total <= 0) fail('This order total is $0. Contact us and we will sort it out.');
  const customer = useAccount || await customerByEmail(db, email);
  const code = await nextOrderCode(db);
  const token = randomToken(16);
  const expires = now() + (cfg.hold_hours || 48) * 3600;
  await db.prepare(`INSERT INTO orders (code, token, email, customer_id, name, phone, method, address, items, subtotal_cents, shipping_cents, tax_cents, discount_cents, points_used, points_earned, total_cents, expires_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
    .bind(code, token, email, customer ? customer.id : null, name, clean(cust.phone, 30), method, JSON.stringify(address), JSON.stringify(q.lines),
      q.subtotal, q.shipping, q.tax, q.discount, q.points_used, customer ? q.points_earned : 0, q.total, expires).run();
  if (q.points_used && useAccount) await addPoints(db, useAccount.id, -q.points_used, 'Points used on ' + code, code);
  const order = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(code).first();
  const link = new URL(request.url).origin + '/shop/order/' + code + '/' + token;
  if (orderEmailsOn(env)) await sendMail(env, orderEmail(order, cfg, link, 'placed')).catch((e) => console.error(e));
  if (env.ADMIN_EMAIL && mailReady(env)) await sendMail(env, { to: env.ADMIN_EMAIL, subject: 'New order ' + code + ' · ' + usd(q.total), text: name + ' (' + email + ') placed ' + code + ' for ' + usd(q.total) + ', ' + method + '. Waiting on Zelle.' }).catch(() => {});
  return json({ order: publicOrder(order) });
});

on('GET', '/orders/:code', async ({ db, params, url }) => {
  await expireOrders(db);
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(params.code.toUpperCase()).first();
  if (!o || !same(o.token, url.searchParams.get('t'))) fail('Order not found.', 404);
  return json({ order: publicOrder(o) });
});

function orderEmail(o, cfg, link, kind) {
  const items = parseJSON(o.items, []).map((i) => i.qty + ' × ' + i.name + (i.size ? ' (' + i.size + ')' : '') + '  ' + usd(i.price_cents * i.qty)).join('\n');
  const z = cfg.zelle || {};
  const texts = {
    placed: 'Thanks for your order ' + o.code + '.\n\nTo finish, send ' + usd(o.total_cents) + ' with Zelle to ' + (z.handle || '(Zelle details on your order page)') + (z.name ? ' (' + z.name + ')' : '') + ' and put ' + o.code + ' in the memo. Your order is held for ' + (cfg.hold_hours || 48) + ' hours.',
    paid: 'We got your payment for ' + o.code + '. We are getting your order ready.',
    shipped: 'Your order ' + o.code + ' is on its way.' + (o.tracking_number ? '\nTracking: ' + o.tracking_number + (o.tracking_url ? '\n' + o.tracking_url : '') : ''),
    ready_for_pickup: 'Your order ' + o.code + ' is ready for pickup.' + (cfg.shipping && cfg.shipping.pickup_note ? ' ' + cfg.shipping.pickup_note : '') + ' Bring your order code.'
  };
  const subjects = { placed: 'Your BloomPrint order ' + o.code + ': send your Zelle payment', paid: 'Payment received for ' + o.code, shipped: 'Your BloomPrint order ' + o.code + ' has shipped', ready_for_pickup: 'Your BloomPrint order ' + o.code + ' is ready for pickup' };
  return { to: o.email, subject: subjects[kind], text: texts[kind] + '\n\n' + items + '\n\nTotal: ' + usd(o.total_cents) + '\n\nOrder page: ' + link + '\n\nBloomPrint' };
}

// ---- Zelle bank alerts (posted by the email worker) ----
on('POST', '/zelle/ingest', async ({ db, env, request, body }) => {
  const secret = request.headers.get('x-ingest-secret');
  if (!env.ZELLE_INGEST_SECRET || !same(secret, env.ZELLE_INGEST_SECRET)) fail('Not allowed.', 401);
  const p = body.parsed || parseZelleEmail(body.raw || '');
  if (!p || !p.amount_cents) return json({ ok: false, status: 'ignored', note: 'Not a Zelle payment email.' });
  if (p.txn) {
    const dup = await db.prepare('SELECT id FROM payments WHERE txn = ?').bind(p.txn).first();
    if (dup) return json({ ok: true, status: 'duplicate' });
  }
  const result = await applyPayment(db, env, request, p);
  return json(Object.assign({ ok: true }, result));
});

async function applyPayment(db, env, request, p) {
  await expireOrders(db);
  const { results: open } = await db.prepare("SELECT * FROM orders WHERE status IN ('awaiting_payment', 'expired') AND created_at > datetime('now', '-14 days')").all();
  const m = matchPayment(p, open);
  await db.prepare('INSERT INTO payments (txn, sender, amount_cents, memo, sent_on, order_code, status, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)')
    .bind(p.txn || null, clean(p.sender, 80), p.amount_cents, clean(p.memo, 200), clean(p.sent_on, 40), m.order_code || null, m.status, m.note).run();
  if (m.status === 'matched') {
    const o = open.find((x) => x.code === m.order_code);
    if (await markPaid(db, o, p.txn)) await afterPaid(db, env, request, o.code);
  }
  return m;
}

async function afterPaid(db, env, request, code) {
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(code).first();
  if (orderEmailsOn(env)) {
    const cfg = await getConfig(db);
    await sendMail(env, orderEmail(o, cfg, new URL(request.url).origin + '/shop/order/' + o.code + '/' + o.token, 'paid')).catch((e) => console.error(e));
  }
}

// ======================= admin =======================
async function isAdmin(request, env) {
  const v = await unsign(cookies(request).bp_admin, env.SESSION_SECRET);
  if (!v) return false;
  const exp = Number(v.split(':')[1]);
  return v.startsWith('admin:') && exp > now();
}

on('POST', '/admin/login', async ({ env, db, body, request }) => {
  if (!env.ADMIN_PASSWORD || !env.SESSION_SECRET) fail('Set ADMIN_PASSWORD and SESSION_SECRET in Cloudflare first (README step 4).', 503);
  await limit(db, request, 'admin', 10, 900);
  if (!same(String(body.password || ''), env.ADMIN_PASSWORD)) fail('Wrong password.', 401);
  const days = 14;
  const cookie = await sign('admin:' + (now() + days * 86400), env.SESSION_SECRET);
  return json({ ok: true }, 200, { 'set-cookie': setCookie('bp_admin', cookie, days * 86400, '/shop') });
});
on('POST', '/admin/logout', async () => json({ ok: true }, 200, { 'set-cookie': setCookie('bp_admin', '', 0, '/shop') }));

on('GET', '/admin/summary', async ({ db, env }) => {
  await expireOrders(db);
  const count = async (sql) => ((await db.prepare(sql).first()) || {}).n || 0;
  return json({
    awaiting: await count("SELECT COUNT(*) n FROM orders WHERE status = 'awaiting_payment'"),
    to_ship: await count("SELECT COUNT(*) n FROM orders WHERE status = 'paid'"),
    unmatched: await count("SELECT COUNT(*) n FROM payments WHERE status = 'unmatched'"),
    customers: await count('SELECT COUNT(*) n FROM customers'),
    subscribers: await count('SELECT COUNT(*) n FROM subscribers'),
    services: { email: mailReady(env), order_emails: orderEmailsOn(env), shippo: shippoReady(env), images: !!env.IMAGES, zelle_ingest: !!env.ZELLE_INGEST_SECRET }
  });
}, { admin: true });

// The newest shop activity, for the updates feed on the admin home page.
on('GET', '/admin/activity', async ({ db }) => {
  const rows = async (sql) => (await db.prepare(sql).all()).results;
  const events = [];
  const add = (type, at, title, text, code) => { if (at) events.push({ type, at, title, text, code: code || '' }); };
  for (const o of await rows('SELECT code, name, status, total_cents, tracking_number, created_at, paid_at, shipped_at FROM orders ORDER BY id DESC LIMIT 40')) {
    const total = '$' + (o.total_cents / 100).toFixed(2);
    add('order', o.created_at, o.code, 'New order from ' + o.name + ', ' + total, o.code);
    add('order', o.paid_at, o.code, 'Paid, ' + total, o.code);
    add('order', o.shipped_at, o.code, 'Shipped to ' + o.name + (o.tracking_number ? ', tracking ' + o.tracking_number : ''), o.code);
  }
  for (const p of await rows("SELECT sender, amount_cents, received_at FROM payments WHERE status = 'unmatched' ORDER BY id DESC LIMIT 20")) add('payment', p.received_at, 'Payment to check', '$' + (p.amount_cents / 100).toFixed(2) + (p.sender ? ' from ' + p.sender : ''));
  for (const c of await rows('SELECT email, created_at FROM customers ORDER BY id DESC LIMIT 20')) add('customer', c.created_at, 'New points member', c.email);
  for (const s of await rows('SELECT email, created_at FROM subscribers ORDER BY created_at DESC LIMIT 20')) add('customer', s.created_at, 'Joined the email list', s.email);
  for (const n of await rows('SELECT n.email, n.created_at, COALESCE(p.name, n.product) product FROM notify_requests n LEFT JOIN products p ON p.key = n.product ORDER BY n.id DESC LIMIT 20')) add('customer', n.created_at, 'Wants to know when it is back', n.product + ', ' + n.email);
  events.sort((a, b) => b.at.localeCompare(a.at));
  return json({ events: events.slice(0, 80) });
}, { admin: true });

// ---- products ----
on('GET', '/admin/products', async ({ db }) => json({ products: await listProducts(db, { includeHidden: true }) }), { admin: true });
on('PUT', '/admin/products/:key', async ({ db, params, body }) => {
  const key = params.key.toLowerCase();
  if (!/^[a-z0-9-]{2,40}$/.test(key)) fail('Product key: 2–40 lowercase letters, numbers or dashes.');
  const p = body.product || {};
  const status = ['active', 'sold_out', 'coming_soon', 'hidden'].includes(p.status) ? p.status : 'hidden';
  const arr = (v) => JSON.stringify(Array.isArray(v) ? v.map((x) => typeof x === 'string' ? clean(x, 4000) : x) : []);
  const imgs = (Array.isArray(p.imgs) ? p.imgs : []).map((i) => ({ src: clean(i.src, 300), fit: i.fit === 'contain' ? 'contain' : 'cover', pos: clean(i.pos || 'center', 20), blend: i.blend === 'multiply' ? 'multiply' : 'normal' })).filter((i) => i.src);
  await db.prepare(`INSERT INTO products (key, name, price_cents, status, cat, fit, swap, sizes, sold_sizes, eyebrow, description, details, images, weight_oz, sort, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
    ON CONFLICT(key) DO UPDATE SET name=excluded.name, price_cents=excluded.price_cents, status=excluded.status, cat=excluded.cat, fit=excluded.fit, swap=excluded.swap,
    sizes=excluded.sizes, sold_sizes=excluded.sold_sizes, eyebrow=excluded.eyebrow, description=excluded.description, details=excluded.details, images=excluded.images,
    weight_oz=excluded.weight_oz, sort=excluded.sort, updated_at=excluded.updated_at`)
    .bind(key, clean(p.name, 120) || key, Math.max(0, Math.round(Number(p.price_cents) || 0)), status, clean(p.cat || 'tees', 30), ['over', 'reg', 'loose'].includes(p.fit) ? p.fit : '', p.swap ? 1 : 0,
      arr(p.sizes), arr(p.sold_sizes), clean(p.eyebrow || 'BloomPrint', 120), arr(p.desc), arr(p.details), JSON.stringify(imgs), Math.max(1, Math.round(Number(p.weight_oz) || 10)), Math.round(Number(p.sort) || 0)).run();
  const row = await db.prepare('SELECT * FROM products WHERE key = ?').bind(key).first();
  return json({ product: productRow(row) });
}, { admin: true });
on('DELETE', '/admin/products/:key', async ({ db, params }) => {
  await db.prepare('DELETE FROM products WHERE key = ?').bind(params.key).run();
  return json({ ok: true });
}, { admin: true });

// ---- photo uploads (R2) ----
on('POST', '/admin/upload', async ({ env, request }) => {
  if (!env.IMAGES) fail('Photo uploads need the IMAGES storage bucket (README, optional step). Until then, add photos to public/img in the repo.', 503);
  const type = request.headers.get('content-type') || '';
  if (!/^image\/(jpeg|png|webp|gif)$/.test(type)) fail('Upload a JPG, PNG, WebP or GIF.');
  const buf = await request.arrayBuffer();
  if (buf.byteLength > 8 * 1024 * 1024) fail('That photo is over 8 MB.');
  const ext = type.split('/')[1].replace('jpeg', 'jpg');
  const key = new Date().toISOString().slice(0, 10) + '-' + randomToken(6) + '.' + ext;
  await env.IMAGES.put(key, buf, { httpMetadata: { contentType: type, cacheControl: 'public, max-age=31536000, immutable' } });
  return json({ src: '/shop/media/' + key });
}, { admin: true });

// ---- orders ----
on('GET', '/admin/orders', async ({ db, url }) => {
  await expireOrders(db);
  const status = url.searchParams.get('status');
  const q = (url.searchParams.get('q') || '').trim();
  let sql = 'SELECT * FROM orders'; const args = []; const where = [];
  if (status === 'open') where.push("status IN ('awaiting_payment', 'paid', 'ready_for_pickup')");
  else if (status && status !== 'all') { where.push('status = ?'); args.push(status); }
  if (q) { where.push('(code LIKE ? OR email LIKE ? OR name LIKE ?)'); args.push('%' + q + '%', '%' + q + '%', '%' + q + '%'); }
  if (where.length) sql += ' WHERE ' + where.join(' AND ');
  sql += ' ORDER BY id DESC LIMIT 200';
  const { results } = await db.prepare(sql).bind(...args).all();
  return json({ orders: results.map((o) => Object.assign({}, o, { items: parseJSON(o.items, []), address: parseJSON(o.address, {}) })) });
}, { admin: true });

on('POST', '/admin/orders/:code/status', async ({ db, env, request, params, body }) => {
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(params.code).first();
  if (!o) fail('Order not found.', 404);
  const to = body.status;
  const allowed = ['awaiting_payment', 'paid', 'shipped', 'ready_for_pickup', 'completed', 'cancelled'];
  if (!allowed.includes(to)) fail('Unknown status.');
  if (to === 'paid') {
    if (!(await markPaid(db, o, clean(body.payment_ref || 'manual', 60)))) fail('Only unpaid orders can be marked paid.');
    await afterPaid(db, env, request, o.code);
  } else {
    if (to === 'cancelled' && ['awaiting_payment'].includes(o.status) && o.points_used && o.customer_id) await addPoints(db, o.customer_id, o.points_used, 'Points returned: order cancelled', o.code);
    const fields = { status: to };
    if (to === 'shipped') { fields.shipped_at = new Date().toISOString(); if (body.tracking_number) { fields.tracking_number = clean(body.tracking_number, 60); fields.tracking_url = clean(body.tracking_url, 300); fields.carrier = clean(body.carrier, 30); } }
    const keys = Object.keys(fields);
    await db.prepare('UPDATE orders SET ' + keys.map((k) => k + ' = ?').join(', ') + ' WHERE id = ?').bind(...keys.map((k) => fields[k]), o.id).run();
    if ((to === 'shipped' || to === 'ready_for_pickup') && orderEmailsOn(env) && body.notify !== false) {
      const fresh = await db.prepare('SELECT * FROM orders WHERE id = ?').bind(o.id).first();
      await sendMail(env, orderEmail(fresh, await getConfig(db), new URL(request.url).origin + '/shop/order/' + o.code + '/' + o.token, to)).catch((e) => console.error(e));
    }
  }
  return json({ ok: true });
}, { admin: true });

on('POST', '/admin/orders/:code/notes', async ({ db, params, body }) => {
  await db.prepare('UPDATE orders SET notes = ? WHERE code = ?').bind(clean(body.notes, 2000), params.code).run();
  return json({ ok: true });
}, { admin: true });

// ---- shipping labels (Shippo) ----
on('POST', '/admin/orders/:code/rates', async ({ db, env, params, body }) => {
  if (!shippoReady(env)) fail('Add SHIPPO_API_KEY in Cloudflare to buy labels (README step 7).', 503);
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(params.code).first();
  if (!o) fail('Order not found.', 404);
  if (o.method !== 'ship') fail('This is a pickup order.');
  const cfg = await getConfig(db, { includePrivate: true });
  const items = parseJSON(o.items, []);
  const weight = Number(body.weight_oz) || items.reduce((n, i) => n + (i.weight_oz || 10) * i.qty, 0) + 2;
  const parcel = Object.assign({}, cfg.parcel, body.parcel || {}, { weight_oz: weight });
  const r = await shippoRates(env, cfg.ship_from, Object.assign({}, o, { address: parseJSON(o.address, {}) }), parcel);
  return json(Object.assign({ parcel }, r));
}, { admin: true });

on('POST', '/admin/orders/:code/label', async ({ db, env, request, params, body }) => {
  if (!shippoReady(env)) fail('Add SHIPPO_API_KEY in Cloudflare to buy labels.', 503);
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(params.code).first();
  if (!o) fail('Order not found.', 404);
  if (o.label_url) fail('This order already has a label. Open it from the order.');
  if (!body.rate_id) fail('Pick a rate first.');
  const t = await shippoBuy(env, clean(body.rate_id, 80));
  await db.prepare('UPDATE orders SET label_url = ?, tracking_number = ?, tracking_url = ?, carrier = ? WHERE id = ?').bind(t.label_url, t.tracking_number, t.tracking_url, t.carrier, o.id).run();
  return json(t);
}, { admin: true });

// ---- payments ----
on('GET', '/admin/payments', async ({ db }) => {
  const { results } = await db.prepare('SELECT * FROM payments ORDER BY id DESC LIMIT 200').all();
  return json({ payments: results });
}, { admin: true });
on('POST', '/admin/payments/:id/match', async ({ db, env, request, params, body }) => {
  const p = await db.prepare('SELECT * FROM payments WHERE id = ?').bind(Number(params.id)).first();
  if (!p) fail('Payment not found.', 404);
  if (body.ignore) { await db.prepare("UPDATE payments SET status = 'ignored', note = ? WHERE id = ?").bind(clean(body.note || 'Ignored in admin', 200), p.id).run(); return json({ ok: true }); }
  const o = await db.prepare('SELECT * FROM orders WHERE code = ?').bind(clean(body.order_code, 20).toUpperCase()).first();
  if (!o) fail('Order not found.');
  if (!(await markPaid(db, o, p.txn || 'payment-' + p.id))) fail('That order is not waiting on payment.');
  await db.prepare("UPDATE payments SET status = 'matched', order_code = ?, note = ? WHERE id = ?").bind(o.code, 'Matched by hand' + (o.total_cents !== p.amount_cents ? ' (amount was ' + usd(p.amount_cents) + ', order ' + usd(o.total_cents) + ')' : ''), p.id).run();
  await afterPaid(db, env, request, o.code);
  return json({ ok: true });
}, { admin: true });
// Paste a bank alert by hand (for testing, or if forwarding is down).
on('POST', '/admin/payments/paste', async ({ db, env, request, body }) => {
  const p = parseZelleEmail(String(body.raw || ''));
  if (!p) fail('Could not read a Zelle payment from that text.');
  if (p.txn && await db.prepare('SELECT id FROM payments WHERE txn = ?').bind(p.txn).first()) fail('That payment was already recorded.');
  return json(Object.assign({ parsed: p }, await applyPayment(db, env, request, p)));
}, { admin: true });

// ---- customers & points ----
on('GET', '/admin/customers', async ({ db, url }) => {
  const q = (url.searchParams.get('q') || '').trim();
  const { results } = q
    ? await db.prepare('SELECT * FROM customers WHERE email LIKE ? ORDER BY id DESC LIMIT 200').bind('%' + q + '%').all()
    : await db.prepare('SELECT * FROM customers ORDER BY id DESC LIMIT 200').all();
  return json({ customers: results });
}, { admin: true });
on('POST', '/admin/customers/:id/points', async ({ db, params, body }) => {
  const delta = Math.round(Number(body.delta) || 0);
  if (!delta) fail('Enter a number of points, like 50 or -20.');
  await addPoints(db, Number(params.id), delta, clean(body.reason || 'Adjusted in admin', 120));
  return json({ ok: true });
}, { admin: true });
on('GET', '/admin/subscribers.csv', async ({ db }) => {
  const { results } = await db.prepare('SELECT email, source, created_at FROM subscribers ORDER BY created_at').all();
  const csv = 'email,source,created_at\n' + results.map((r) => [r.email, r.source, r.created_at].map((v) => '"' + String(v).replace(/"/g, '""') + '"').join(',')).join('\n');
  return new Response(csv, { headers: { 'content-type': 'text/csv', 'content-disposition': 'attachment; filename="bloomprint-subscribers.csv"' } });
}, { admin: true });
on('GET', '/admin/notify', async ({ db }) => {
  const { results } = await db.prepare("SELECT product, COUNT(*) n, GROUP_CONCAT(email, ', ') emails FROM notify_requests WHERE notified = 0 GROUP BY product").all();
  return json({ requests: results });
}, { admin: true });

// ---- site content ----
on('GET', '/admin/content', async ({ db }) => {
  const { results } = await db.prepare('SELECT * FROM content ORDER BY type, sort, id').all();
  return json({ items: results.map((r) => ({ id: r.id, type: r.type, sort: r.sort, data: parseJSON(r.data, {}) })) });
}, { admin: true });
on('POST', '/admin/content', async ({ db, body }) => {
  const type = ['diary', 'community', 'handle'].includes(body.type) ? body.type : fail('Unknown content type.');
  const d = body.data || {};
  const data = type === 'diary' ? { date: /^\d{4}-\d{2}-\d{2}$/.test(d.date) ? d.date : fail('Pick a date.'), title: clean(d.title, 120) || fail('Add a title.'), body: clean(d.body, 6000), img: clean(d.img, 300) }
    : type === 'community' ? { src: clean(d.src, 300) || fail('Add a photo.'), alt: clean(d.alt, 200) }
    : { handle: clean(d.handle, 60).replace(/^@/, '').toLowerCase() || fail('Add a handle.') };
  if (body.id) await db.prepare('UPDATE content SET data = ?, sort = ? WHERE id = ?').bind(JSON.stringify(data), Math.round(Number(body.sort) || 0), Number(body.id)).run();
  else await db.prepare('INSERT INTO content (type, data, sort) VALUES (?, ?, ?)').bind(type, JSON.stringify(data), Math.round(Number(body.sort) || 0)).run();
  return json({ ok: true });
}, { admin: true });
on('DELETE', '/admin/content/:id', async ({ db, params }) => {
  await db.prepare('DELETE FROM content WHERE id = ?').bind(Number(params.id)).run();
  return json({ ok: true });
}, { admin: true });

// ---- partners: stores that may stock the line, manufacturers, and the people we send product to ----
// Private admin data only. It lives in D1 and is never part of the storefront or the public repo.
const PARTNER_STATUS = { stockist: ['draft', 'sent', 'replied', 'interested', 'ordering', 'passed'], maker: ['researching', 'contacted', 'replied', 'sampling', 'approved', 'not_a_fit'], person: ['to_send', 'prospect', 'contacted', 'sent', 'delivered', 'posted', 'passed'] };
const PARTNER_FIELDS = {
  stockist: ['contact', 'email', 'phone', 'website', 'city', 'country', 'sent_on', 'replied_on', 'follow_up_on', 'notes'],
  maker: ['activity', 'contact', 'email', 'phone', 'website', 'region', 'location', 'makes', 'details', 'moq', 'sample_cost', 'unit_price', 'lead_time', 'contacted_on', 'replied_on', 'follow_up_on', 'notes'],
  person: ['role', 'sport', 'content', 'why', 'audience', 'audience_on', 'instagram', 'email', 'phone', 'stylist', 'stylist_instagram', 'height', 'size', 'jacket_size', 'shirt_size', 'hoodie_size', 'sweater_size', 'jeans_size', 'trousers_size', 'shoe_size', 'address', 'location', 'follow_up_on', 'notes']
};
// The dated histories on each entry, and what type each column is.
const PARTNER_LOGS = {
  stockist: { actions: { task: 'text', owner: 'text', due: 'date', done: 'bool' }, orders: { date: 'date', items: 'text', qty: 'int', total_cents: 'int', paid: 'bool' }, comms: { date: 'date', who: 'text', summary: 'long' } },
  person: { actions: { task: 'text', owner: 'text', due: 'date', done: 'bool' }, sends: { sent_on: 'date', delivered_on: 'date', items: 'long', tracking: 'text', value: 'text', note: 'text' }, comms: { date: 'date', who: 'text', summary: 'long' } },
  maker: {
    actions: { task: 'text', owner: 'text', due: 'date', done: 'bool' },
    samples: { date: 'date', item: 'text', stage: 'text', cost: 'text', note: 'long' },
    pricing: { product: 'text', price: 'text', moq: 'text', note: 'text' },
    orders: { date: 'date', type: 'text', number: 'text', items: 'long', qty: 'int', cost: 'text', stage: 'text', paid: 'bool', note: 'text' },
    comms: { date: 'date', who: 'text', summary: 'long' }
  }
};
const multiline = (v) => String(v == null ? '' : v).replace(/[\u0000-\u0009\u000b-\u001f]/g, ' ').trim().slice(0, 4000);
async function partnersTable(db) {
  await db.prepare("CREATE TABLE IF NOT EXISTS partners (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE(kind, name))").run();
}
const partnerKind = (k) => (Object.hasOwn(PARTNER_STATUS, k) ? k : fail('Unknown list.'));
const partnerRow = (r) => ({ ...parseJSON(r.data, {}), id: r.id, kind: r.kind, name: r.name, status: r.status, updated_at: r.updated_at });
function partnerInput(kind, p) {
  const name = clean(p.name, 160) || fail('Add a name.');
  const status = PARTNER_STATUS[kind].includes(p.status) ? p.status : PARTNER_STATUS[kind][0];
  const data = {};
  for (const f of PARTNER_FIELDS[kind]) data[f] = f === 'notes' || f === 'details' || f === 'makes' || f === 'address' || f === 'content' || f === 'why' ? multiline(p[f]) : f.endsWith('_on') ? (/^\d{4}-\d{2}-\d{2}$/.test(p[f]) ? p[f] : '') : clean(p[f], 300);
  for (const [log, columns] of Object.entries(PARTNER_LOGS[kind])) {
    data[log] = (Array.isArray(p[log]) ? p[log] : []).slice(0, 500).map((row) => Object.fromEntries(Object.entries(columns).map(([c, type]) => [c,
      type === 'date' ? (/^\d{4}-\d{2}-\d{2}$/.test(row[c]) ? row[c] : '') : type === 'int' ? Math.max(0, Math.round(Number(row[c]) || 0)) : type === 'bool' ? !!row[c] : type === 'long' ? multiline(row[c]) : clean(row[c], 500)])));
  }
  if (p.starred) data.starred = true;
  return { name, status, data: JSON.stringify(data) };
}
on('GET', '/admin/partners', async ({ db, url }) => {
  const kind = url.searchParams.get('kind') === 'all' ? '' : partnerKind(url.searchParams.get('kind'));
  await partnersTable(db);
  const { results } = await db.prepare("SELECT * FROM partners WHERE ? IN ('', kind) ORDER BY name COLLATE NOCASE").bind(kind).all();
  return json({ items: results.map(partnerRow) });
}, { admin: true });
on('POST', '/admin/partners', async ({ db, body }) => {
  const kind = partnerKind(body.kind);
  await partnersTable(db);
  if (Array.isArray(body.items)) { // bulk add; names already on the list are left as they are
    let added = 0;
    for (const item of body.items.slice(0, 500)) {
      const p = partnerInput(kind, item);
      const r = await db.prepare('INSERT OR IGNORE INTO partners (kind, name, status, data) VALUES (?, ?, ?, ?)').bind(kind, p.name, p.status, p.data).run();
      added += (r.meta && r.meta.changes) || 0;
    }
    return json({ ok: true, added });
  }
  const p = partnerInput(kind, body.item || {});
  const id = Number(body.item && body.item.id) || 0;
  const clash = await db.prepare('SELECT id FROM partners WHERE kind = ? AND name = ? COLLATE NOCASE AND id != ?').bind(kind, p.name, id).first();
  if (clash) fail('That name is already on the list.');
  if (id && body.item.updated_at) { // someone (or another tab) saved this entry after it was opened here
    const cur = await db.prepare('SELECT updated_at FROM partners WHERE id = ?').bind(id).first();
    if (cur && cur.updated_at !== body.item.updated_at) fail('This entry was changed somewhere else. Copy anything new you typed, press Discard, then add it again.', 409);
  }
  if (id) await db.prepare("UPDATE partners SET name = ?, status = ?, data = ?, updated_at = datetime('now') WHERE id = ? AND kind = ?").bind(p.name, p.status, p.data, id, kind).run();
  else await db.prepare('INSERT INTO partners (kind, name, status, data) VALUES (?, ?, ?, ?)').bind(kind, p.name, p.status, p.data).run();
  const row = await db.prepare('SELECT id FROM partners WHERE kind = ? AND name = ?').bind(kind, p.name).first();
  return json({ ok: true, id: row.id });
}, { admin: true });
// The star on a person: { on: true }. Changes nothing else, so quick clicks can't clash with an open entry.
on('POST', '/admin/partners/:id/star', async ({ db, params, body }) => {
  await partnersTable(db);
  const r = await db.prepare('SELECT data FROM partners WHERE id = ?').bind(Number(params.id)).first();
  if (!r) fail('That entry is no longer on the list.', 404);
  const { starred, ...data } = parseJSON(r.data, {}); if (body.on) data.starred = true;
  await db.prepare('UPDATE partners SET data = ? WHERE id = ?').bind(JSON.stringify(data), Number(params.id)).run();
  return json({ ok: true });
}, { admin: true });
// Weekly follower refresh: { day, counts: { handle: '21.3K' } }. Touches only the count and its date.
on('POST', '/admin/partners/followers', async ({ db, body }) => {
  await partnersTable(db);
  const day = /^\d{4}-\d{2}-\d{2}$/.test(body.day) ? body.day : new Date().toISOString().slice(0, 10);
  const key = (v) => String(v || '').trim().replace(/^@/, '').toLowerCase();
  const counts = new Map(Object.entries(body.counts || {}).filter(([, n]) => /^\d[\d.,]*[KMB]?$/i.test(String(n))).map(([h, n]) => [key(h), String(n).toUpperCase()]));
  const { results } = await db.prepare("SELECT id, data FROM partners WHERE kind = 'person'").all();
  let updated = 0;
  for (const r of results) {
    const data = parseJSON(r.data, {}); const n = counts.get(key(data.instagram)); if (!n) continue;
    await db.prepare('UPDATE partners SET data = ? WHERE id = ?').bind(JSON.stringify({ ...data, audience: n, audience_on: day }), r.id).run(); updated++;
  }
  return json({ ok: true, updated });
}, { admin: true });
on('DELETE', '/admin/partners/:id', async ({ db, params }) => {
  await partnersTable(db);
  await db.prepare('DELETE FROM partners WHERE id = ?').bind(Number(params.id)).run();
  return json({ ok: true });
}, { admin: true });

// ---- settings ----
on('GET', '/admin/settings', async ({ db }) => json(await getConfig(db, { includePrivate: true })), { admin: true });
on('PUT', '/admin/settings', async ({ db, body }) => {
  const allowed = Object.keys(DEFAULT_CONFIG);
  const stmts = [];
  for (const k of Object.keys(body || {})) if (allowed.includes(k)) stmts.push(db.prepare('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)').bind(k, JSON.stringify(body[k])));
  if (stmts.length) await db.batch(stmts);
  return json(await getConfig(db, { includePrivate: true }));
}, { admin: true });
