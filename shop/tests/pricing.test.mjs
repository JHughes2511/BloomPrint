import test from 'node:test';
import assert from 'node:assert/strict';
import { priceOrder } from '../lib/pricing.js';

const products = {
  sky: { key: 'sky', name: 'Sky', price_cents: 5000, status: 'active', sizes: ['S', 'M'], sold_sizes: ['S'], weight_oz: 10 },
  nuff: { key: 'nuff', name: 'Nuff', price_cents: 6000, status: 'sold_out', sizes: ['M'], sold_sizes: [] }
};
const config = { shipping: { flat_cents: 800, free_over_cents: 15000, pickup: true }, points: { w_per_dollar: 20, earn_per_dollar: 1 }, tax_bps: 0 };

test('prices a basic order with flat shipping', () => {
  const q = priceOrder({ items: [{ product: 'sky', size: 'M', qty: 2 }], products, config, method: 'ship' });
  assert.deepEqual([q.subtotal, q.shipping, q.total, q.points_earned], [10000, 800, 10800, 100]);
});
test('free shipping over the threshold, free pickup', () => {
  assert.equal(priceOrder({ items: [{ product: 'sky', size: 'M', qty: 3 }], products, config, method: 'ship' }).shipping, 0);
  assert.equal(priceOrder({ items: [{ product: 'sky', size: 'M', qty: 1 }], products, config, method: 'pickup' }).shipping, 0);
});
test('points come off in whole dollars', () => {
  const q = priceOrder({ items: [{ product: 'sky', size: 'M', qty: 1 }], products, config, method: 'pickup', pointsAvailable: 130, usePoints: true });
  assert.deepEqual([q.discount, q.points_used, q.total], [600, 120, 4400]);
});
test('points never exceed the subtotal', () => {
  const q = priceOrder({ items: [{ product: 'sky', size: 'M', qty: 1 }], products, config, method: 'pickup', pointsAvailable: 99999, usePoints: true });
  assert.equal(q.discount, 5000);
});
test('tax applies after points', () => {
  const q = priceOrder({ items: [{ product: 'sky', size: 'M', qty: 1 }], products, config: Object.assign({}, config, { tax_bps: 887 }), method: 'pickup' });
  assert.equal(q.tax, 444);
});
test('rejects sold-out items, sold-out sizes, missing sizes and bad quantities', () => {
  assert.throws(() => priceOrder({ items: [{ product: 'nuff', size: 'M', qty: 1 }], products, config, method: 'ship' }), /not available/);
  assert.throws(() => priceOrder({ items: [{ product: 'sky', size: 'S', qty: 1 }], products, config, method: 'ship' }), /sold out/);
  assert.throws(() => priceOrder({ items: [{ product: 'sky', size: '', qty: 1 }], products, config, method: 'ship' }), /size/);
  assert.throws(() => priceOrder({ items: [{ product: 'sky', size: 'M', qty: 50 }], products, config, method: 'ship' }), /Quantity/);
  assert.throws(() => priceOrder({ items: [], products, config, method: 'ship' }), /empty/);
});
