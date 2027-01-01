import test from 'node:test';
import assert from 'node:assert/strict';
import { parseZelleEmail, findCode, matchPayment } from '../lib/zelle.js';

// Text laid out like the Chase alert (screenshot shared Dec 2026); names and numbers are made up.
const CHASE = `CHASE
You received money with Zelle®
Jordan Smith sent you money
Amount
$55.00
Sent on
Dec 20, 2026
Transaction number
1234567890
Memo
BLM-1001
Jordan Smith is registered with a Zelle® member bank, so this money will be in your account within minutes.`;

test('reads a Chase Zelle alert', () => {
  const p = parseZelleEmail(CHASE);
  assert.equal(p.sender, 'Jordan Smith');
  assert.equal(p.amount_cents, 5500);
  assert.equal(p.txn, '1234567890');
  assert.equal(p.memo, 'BLM-1001');
  assert.equal(p.code, 'BLM-1001');
  assert.equal(p.sent_on, 'Dec 20, 2026');
});

test('reads the HTML version with labels and values in table cells', () => {
  const html = '<table><tr><td>Amount</td><td>$1,185.00</td></tr><tr><td>Memo</td><td>order blm 1042 thanks</td></tr><tr><td>Transaction number</td><td>98765</td></tr></table><p>Ann Lee sent you money with Zelle&reg;</p>';
  const p = parseZelleEmail(html);
  assert.equal(p.amount_cents, 118500);
  assert.equal(p.code, 'BLM-1042');
  assert.equal(p.txn, '98765');
});

test('alert with no memo', () => {
  const p = parseZelleEmail(CHASE.replace('Memo\nBLM-1001\n', ''));
  assert.equal(p.memo, '');
  assert.equal(p.code, '');
});

test('finds codes typed loosely', () => {
  for (const s of ['BLM-1001', 'blm1001', 'Blm 1001', 'BLM_1001', 'BLM#1001', 'for blm-1001 tee']) assert.equal(findCode(s), 'BLM-1001', s);
  assert.equal(findCode('hello'), '');
});

test('matching rules', () => {
  const open = [{ code: 'BLM-1001', total_cents: 5500, name: 'Jordan Smith' }, { code: 'BLM-1002', total_cents: 6800, name: 'Ann Lee' }];
  assert.equal(matchPayment({ code: 'BLM-1001', amount_cents: 5500 }, open).status, 'matched');
  assert.equal(matchPayment({ code: 'BLM-1001', amount_cents: 5000 }, open).status, 'unmatched');
  assert.equal(matchPayment({ code: 'BLM-9999', amount_cents: 5500 }, open).status, 'unmatched');
  const byName = matchPayment({ code: '', sender: 'ANN LEE', amount_cents: 6800 }, open);
  assert.deepEqual([byName.status, byName.order_code], ['matched', 'BLM-1002']);
  assert.equal(matchPayment({ code: '', sender: 'Someone Else', amount_cents: 6800 }, open).status, 'unmatched');
});

test('ignores emails that are not Zelle payments', () => {
  assert.equal(parseZelleEmail('Your statement is ready'), null);
});
