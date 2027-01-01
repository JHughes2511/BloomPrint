// Server-side order pricing. The storefront shows a preview, but this is what the customer pays.
// products: map key -> product row (price_cents, status, sizes[], sold_sizes[], name, weight_oz)
export function priceOrder({ items, products, config, method, pointsAvailable = 0, usePoints = false }) {
  if (!Array.isArray(items) || !items.length) throw new Error('Your bag is empty.');
  if (items.length > 20) throw new Error('Too many items in one order.');
  const lines = [];
  for (const it of items) {
    const p = products[it.product];
    if (!p || p.status !== 'active') throw new Error((p ? p.name : 'An item') + ' is not available right now. Remove it from your bag.');
    const qty = Math.floor(Number(it.qty));
    if (!(qty >= 1 && qty <= 10)) throw new Error('Quantity must be between 1 and 10.');
    const sizes = p.sizes || [];
    const size = String(it.size || '');
    if (sizes.length && !sizes.includes(size)) throw new Error('Choose a size for ' + p.name + '.');
    if ((p.sold_sizes || []).includes(size)) throw new Error(p.name + ' in ' + size + ' is sold out.');
    const same = lines.find((l) => l.product === p.key && l.size === size);
    if (same) same.qty = Math.min(10, same.qty + qty);
    else lines.push({ product: p.key, name: p.name, size, qty, price_cents: p.price_cents, weight_oz: p.weight_oz || 10 });
  }
  const subtotal = lines.reduce((n, l) => n + l.price_cents * l.qty, 0);
  const ship = config.shipping || {};
  const pickup = method === 'pickup';
  if (pickup && !ship.pickup) throw new Error('Pickup is not available right now.');
  const shipping = pickup ? 0 : (ship.free_over_cents && subtotal >= ship.free_over_cents ? 0 : (ship.flat_cents || 0));
  const wRate = (config.points && config.points.w_per_dollar) || 20;
  // Points come off in whole dollars: every `wRate` points = $1.
  const dollars = usePoints ? Math.min(Math.floor(pointsAvailable / wRate), Math.floor(subtotal / 100)) : 0;
  const discount = dollars * 100;
  const points_used = dollars * wRate;
  const tax = Math.round((subtotal - discount) * (config.tax_bps || 0) / 10000);
  const total = subtotal - discount + shipping + tax;
  const earn = (config.points && config.points.earn_per_dollar) || 0;
  const points_earned = Math.floor((subtotal - discount) / 100) * earn;
  return { lines, subtotal, shipping, discount, points_used, tax, total, points_earned };
}
