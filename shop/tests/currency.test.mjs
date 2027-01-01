import { test } from 'node:test';
import assert from 'node:assert/strict';
import { currencyFor, getRates, CURRENCIES } from '../lib/currency.js';

test('visitors get their local currency, others see US dollars', () => {
  assert.equal(currencyFor('US'), 'USD');
  assert.equal(currencyFor('fr'), 'EUR');
  assert.equal(currencyFor('GB'), 'GBP');
  assert.equal(currencyFor('AG'), 'XCD');
  assert.equal(currencyFor('CA'), 'CAD');
  assert.equal(currencyFor('BR'), 'USD');
  assert.equal(currencyFor(''), 'USD');
  for (const c of ['US', 'FR', 'GB', 'AG', 'CA', 'JP', 'AU', 'CH', 'BB']) assert.ok(CURRENCIES[currencyFor(c)]);
});

test('uses live rates, keeps pegged ones fixed', async () => {
  let asked = '';
  const fetchFn = async (url) => { asked = url; return new Response(JSON.stringify({ rates: { EUR: 0.9, GBP: 0.7, XCD: 9 } })); };
  const { rates, live } = await getRates({ fetchFn, cache: null });
  assert.equal(live, true);
  assert.equal(rates.EUR, 0.9);
  assert.equal(rates.USD, 1);
  assert.equal(rates.XCD, 2.70);
  assert.ok(!asked.includes('XCD') && asked.includes('EUR'));
});

test('falls back when the rate service is down', async () => {
  const { rates, live } = await getRates({ fetchFn: async () => { throw new Error('down'); }, cache: null });
  assert.equal(live, false);
  assert.equal(rates.EUR, CURRENCIES.EUR[1]);
});
