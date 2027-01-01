// Database reads and writes shared by the API routes.
import { parseJSON, sha256, cookies, now } from './util.js';

export const DEFAULT_CONFIG = {
  zelle: { name: 'BloomPrint', handle: '' },
  shipping: { flat_cents: 800, free_over_cents: 0, pickup: true, pickup_note: '' },
  points: { signup_bonus: 50, earn_per_dollar: 1, w_per_dollar: 20 },
  tax_bps: 0,
  hold_hours: 48,
  instagram: '',
  policy: [],
  // Private settings: never sent to the storefront.
  ship_from: { name: 'BloomPrint', line1: '', line2: '', city: '', state: '', zip: '', phone: '', email: '' },
  parcel: { length: 12, width: 10, height: 3 }
};
const PRIVATE = ['ship_from', 'parcel'];

export function productRow(r) {
  return {
    key: r.key, name: r.name, price_cents: r.price_cents, status: r.status, cat: r.cat, fit: r.fit, swap: !!r.swap,
    sizes: parseJSON(r.sizes, []), sold_sizes: parseJSON(r.sold_sizes, []), eyebrow: r.eyebrow,
    desc: parseJSON(r.description, []), details: parseJSON(r.details, []), imgs: parseJSON(r.images, []),
    weight_oz: r.weight_oz, sort: r.sort
  };
}
export async function listProducts(db, { includeHidden = false } = {}) {
  const { results } = await db.prepare('SELECT * FROM products ' + (includeHidden ? '' : "WHERE status != 'hidden' ") + 'ORDER BY sort, key').all();
  return results.map(productRow);
}

export async function getConfig(db, { includePrivate = false } = {}) {
  const { results } = await db.prepare('SELECT key, value FROM settings').all();
  const cfg = JSON.parse(JSON.stringify(DEFAULT_CONFIG));
  for (const r of results) { const v = parseJSON(r.value, undefined); if (v !== undefined) cfg[r.key] = (v && typeof v === 'object' && !Array.isArray(v) && cfg[r.key] && typeof cfg[r.key] === 'object') ? Object.assign(cfg[r.key], v) : v; }
  if (!includePrivate) PRIVATE.forEach((k) => delete cfg[k]);
  return cfg;
}

export async function getContent(db) {
  const { results } = await db.prepare('SELECT id, type, data FROM content ORDER BY sort, id').all();
  const out = { diary: [], community: [], handles: [] };
  for (const r of results) {
    const d = parseJSON(r.data, null); if (!d) continue;
    if (r.type === 'diary') out.diary.push(Object.assign({ id: r.id }, d));
    else if (r.type === 'community') out.community.push(Object.assign({ id: r.id }, d));
    else if (r.type === 'handle') out.handles.push(d.handle);
  }
  return out;
}

export async function customerByEmail(db, email) {
  return db.prepare('SELECT * FROM customers WHERE email = ?').bind(email).first();
}
export async function ensureCustomer(db, email, marketing) {
  let c = await customerByEmail(db, email);
  if (!c) {
    await db.prepare('INSERT OR IGNORE INTO customers (email, marketing) VALUES (?, ?)').bind(email, marketing === false ? 0 : 1).run();
    c = await customerByEmail(db, email);
  }
  return c;
}
// Gives the one-time sign-up bonus if this email hasn't had it.
export async function giveSignupBonus(db, customer, bonus) {
  if (!bonus || customer.bonus_given) return;
  const r = await db.prepare('UPDATE customers SET points = points + ?, bonus_given = 1 WHERE id = ? AND bonus_given = 0').bind(bonus, customer.id).run();
  if (r.meta && r.meta.changes) await db.prepare('INSERT INTO points_ledger (customer_id, delta, reason) VALUES (?, ?, ?)').bind(customer.id, bonus, 'Sign-up bonus').run();
}
export async function addPoints(db, customerId, delta, reason, orderCode) {
  if (!delta) return;
  await db.batch([
    db.prepare('UPDATE customers SET points = MAX(0, points + ?) WHERE id = ?').bind(delta, customerId),
    db.prepare('INSERT INTO points_ledger (customer_id, delta, reason, order_code) VALUES (?, ?, ?, ?)').bind(customerId, delta, reason, orderCode || null)
  ]);
}

export async function sessionCustomer(db, request) {
  const t = cookies(request).bp_session;
  if (!t) return null;
  const s = await db.prepare('SELECT customer_id FROM sessions WHERE token_hash = ? AND expires_at > ?').bind(await sha256(t), now()).first();
  if (!s) return null;
  return db.prepare('SELECT * FROM customers WHERE id = ?').bind(s.customer_id).first();
}

export function publicOrder(o) {
  return {
    code: o.code, token: o.token, status: o.status, method: o.method, name: o.name,
    items: parseJSON(o.items, []).map((i) => ({ name: i.name, size: i.size, qty: i.qty, price_cents: i.price_cents })),
    subtotal_cents: o.subtotal_cents, shipping_cents: o.shipping_cents, tax_cents: o.tax_cents, discount_cents: o.discount_cents,
    points_earned: o.points_earned, total_cents: o.total_cents, created_at: o.created_at, expires_at: o.expires_at,
    tracking_number: o.tracking_number || '', tracking_url: o.tracking_url || ''
  };
}

// Closes unpaid orders past their hold time and gives back any points they used.
export async function expireOrders(db) {
  const { results } = await db.prepare("SELECT * FROM orders WHERE status = 'awaiting_payment' AND expires_at < ?").bind(now()).all();
  for (const o of results) {
    const r = await db.prepare("UPDATE orders SET status = 'expired' WHERE id = ? AND status = 'awaiting_payment'").bind(o.id).run();
    if (r.meta && r.meta.changes && o.points_used && o.customer_id) await addPoints(db, o.customer_id, o.points_used, 'Points returned: order expired', o.code);
  }
}

// Marks an order paid (once) and credits the points it earns.
export async function markPaid(db, order, paymentRef) {
  const r = await db.prepare("UPDATE orders SET status = 'paid', paid_at = datetime('now'), payment_ref = ? WHERE id = ? AND status IN ('awaiting_payment', 'expired')").bind(paymentRef || null, order.id).run();
  if (!(r.meta && r.meta.changes)) return false;
  if (order.status === 'expired' && order.points_used && order.customer_id) {
    // Expiring gave these points back; take them again now that it's paid.
    await addPoints(db, order.customer_id, -order.points_used, 'Points used: late payment', order.code);
  }
  if (order.customer_id && order.points_earned) await addPoints(db, order.customer_id, order.points_earned, 'Order ' + order.code, order.code);
  return true;
}

export async function nextOrderCode(db) {
  for (let i = 0; i < 5; i++) {
    const row = await db.prepare('SELECT MAX(id) AS m FROM orders').first();
    const n = 1001 + (row && row.m ? row.m : 0) + i;
    const code = 'BLM-' + n;
    const taken = await db.prepare('SELECT 1 FROM orders WHERE code = ?').bind(code).first();
    if (!taken) return code;
  }
  return 'BLM-' + (Math.floor(Date.now() / 1000) % 900000 + 100000);
}
