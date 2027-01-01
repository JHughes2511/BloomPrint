// Outside services. Each one is optional: without its secret, the feature reports that
// it isn't set up instead of failing the whole site.

// ---- Email (Resend, free tier). Needs RESEND_API_KEY and MAIL_FROM. ----
export function mailReady(env) { return !!(env.RESEND_API_KEY && env.MAIL_FROM); }
export async function sendMail(env, { to, subject, text, html }) {
  if (!mailReady(env)) return { skipped: true };
  const r = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: { authorization: 'Bearer ' + env.RESEND_API_KEY, 'content-type': 'application/json' },
    body: JSON.stringify({ from: env.MAIL_FROM, to: [to], subject, text, html, reply_to: env.MAIL_REPLY_TO || undefined })
  });
  if (!r.ok) throw new Error('Email failed: ' + r.status + ' ' + (await r.text()).slice(0, 200));
  return r.json();
}
// Order emails to customers only go out when SEND_ORDER_EMAILS is "true".
export const orderEmailsOn = (env) => String(env.SEND_ORDER_EMAILS || '').toLowerCase() === 'true';

// ---- Shipping labels (Shippo). Needs SHIPPO_API_KEY. ----
export function shippoReady(env) { return !!env.SHIPPO_API_KEY; }
async function shippo(env, path, body) {
  const r = await fetch('https://api.goshippo.com' + path, {
    method: body ? 'POST' : 'GET',
    headers: { authorization: 'ShippoToken ' + env.SHIPPO_API_KEY, 'content-type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined
  });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error('Shippo: ' + (j.detail || JSON.stringify(j).slice(0, 300)));
  return j;
}

// Returns rates for an order: [{id, carrier, service, amount, days}]
export async function shippoRates(env, from, order, parcel) {
  const a = order.address;
  const shipment = await shippo(env, '/shipments/', {
    address_from: { name: from.name, street1: from.line1, street2: from.line2 || '', city: from.city, state: from.state, zip: from.zip, country: 'US', phone: from.phone || '', email: from.email || '' },
    address_to: { name: order.name, street1: a.line1, street2: a.line2 || '', city: a.city, state: a.state, zip: a.zip, country: a.country || 'US', phone: order.phone || '', email: order.email },
    parcels: [{ length: String(parcel.length), width: String(parcel.width), height: String(parcel.height), distance_unit: 'in', weight: String(parcel.weight_oz), mass_unit: 'oz' }],
    async: false
  });
  const rates = (shipment.rates || []).map((r) => ({ id: r.object_id, carrier: r.provider, service: (r.servicelevel && r.servicelevel.name) || '', amount: r.amount, currency: r.currency, days: r.estimated_days }));
  rates.sort((x, y) => parseFloat(x.amount) - parseFloat(y.amount));
  return { shipment_id: shipment.object_id, rates, messages: shipment.messages || [] };
}

// Buys the label for a chosen rate. Returns {label_url, tracking_number, tracking_url, carrier}
export async function shippoBuy(env, rateId) {
  const t = await shippo(env, '/transactions/', { rate: rateId, label_file_type: 'PDF_4x6', async: false });
  if (t.status !== 'SUCCESS') throw new Error('Shippo could not buy the label: ' + JSON.stringify(t.messages || t.status).slice(0, 300));
  return { label_url: t.label_url, tracking_number: t.tracking_number, tracking_url: t.tracking_url_provider, carrier: (t.rate && t.rate.provider) || '' };
}
