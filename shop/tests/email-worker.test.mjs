import test from 'node:test';
import assert from 'node:assert/strict';
import worker from '../email-worker/worker.js';

const mime = (from, auth, memo) => [
  'Authentication-Results: mx.cloudflare.net; ' + auth,
  'From: Chase <no.reply.alerts@' + from + '>',
  'To: pay@bloomprint.org',
  'Subject: You received money with Zelle',
  'Content-Type: text/plain; charset=utf-8',
  '',
  'Jordan Smith sent you money', 'Amount', '$58.00', 'Sent on', 'Dec 20, 2026', 'Transaction number', '999', 'Memo', memo, ''
].join('\r\n');
const msg = (raw) => ({ raw: new Response(raw).body, forward: async () => {} });

async function deliver(raw) {
  const calls = [];
  globalThis.fetch = async (url, init) => { calls.push({ url, body: JSON.parse(init.body), secret: init.headers['x-ingest-secret'] }); return new Response('{"ok":true}'); };
  await worker.email(msg(raw), { SHOP_URL: 'https://bloomprint.org', ZELLE_INGEST_SECRET: 's' });
  return calls;
}

test('a signed Chase alert is sent to the shop', async () => {
  const calls = await deliver(mime('alertsp.chase.com', 'dkim=pass header.d=alertsp.chase.com; spf=pass', 'BLM-1001'));
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, 'https://bloomprint.org/shop/api/zelle/ingest');
  assert.equal(calls[0].body.parsed.code, 'BLM-1001');
  assert.equal(calls[0].body.parsed.amount_cents, 5800);
});
test('an unsigned look-alike is ignored', async () => {
  assert.equal((await deliver(mime('chase.com', 'dkim=fail header.d=chase.com', 'BLM-1001'))).length, 0);
  assert.equal((await deliver(mime('chase.com.evil.co', 'dkim=pass header.d=chase.com.evil.co', 'BLM-1001'))).length, 0);
  assert.equal((await deliver(mime('evil.co', 'dkim=pass header.d=evil.co', 'BLM-1001'))).length, 0);
});
