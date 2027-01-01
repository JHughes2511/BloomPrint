// Reads a Chase "You received money with Zelle" alert (forwarded from Gmail) and pulls out
// the payment details. Works on the plain-text or HTML version of the email.

export function htmlToText(s) {
  return String(s || '')
    .replace(/<style[\s\S]*?<\/style>/gi, ' ')
    .replace(/<script[\s\S]*?<\/script>/gi, ' ')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(p|div|tr|td|th|li|h\d|table)>/gi, '\n')
    .replace(/<[^>]+>/g, ' ')
    .replace(/&nbsp;/gi, ' ').replace(/&amp;/gi, '&').replace(/&#36;|&dollar;/gi, '$')
    .replace(/&#39;|&apos;/gi, "'").replace(/&quot;/gi, '"').replace(/&lt;/gi, '<').replace(/&gt;/gi, '>')
    .replace(/=\r?\n/g, '')            // quoted-printable soft line breaks
    .replace(/=3D/gi, '=').replace(/=24/gi, '$').replace(/=20/gi, ' ')
    .replace(/[ \t\u00a0]+/g, ' ')
    .replace(/\s*\n\s*/g, '\n');
}

const field = (text, label) => {
  // "Amount $100.00" on one line, or "Amount\n$100.00" across lines.
  const re = new RegExp(label + '\\s*:?\\s*\\n?\\s*([^\\n]+)', 'i');
  const m = text.match(re);
  return m ? m[1].trim() : '';
};

export function parseZelleEmail(raw) {
  const text = htmlToText(raw);
  if (!/zelle/i.test(text)) return null;
  const senderM = text.match(/([A-Z][A-Za-z.'\- ]{1,60}?)\s+sent you money/i);
  const amountStr = field(text, 'Amount');
  const amountM = amountStr.match(/\$?\s*([\d,]+\.\d{2})/) || text.match(/\$\s*([\d,]+\.\d{2})/);
  if (!amountM) return null;
  const amount_cents = Math.round(parseFloat(amountM[1].replace(/,/g, '')) * 100);
  let memo = field(text, 'Memo');
  if (/(is registered with|Go to Zelle|^Questions)/i.test(memo)) memo = '';
  const txn = (field(text, 'Transaction number').match(/[A-Za-z0-9]+/) || [''])[0];
  return {
    sender: senderM ? senderM[1].trim() : '',
    amount_cents,
    sent_on: field(text, 'Sent on'),
    txn,
    memo,
    code: findCode(memo) || findCode(text)
  };
}

export function findCode(s) {
  const m = String(s || '').toUpperCase().replace(/\s+/g, ' ').match(/BLM[\s\-_#]*(\d{3,6})/);
  return m ? 'BLM-' + m[1] : '';
}

// Decide what a payment pays for. `orders` = awaiting-payment orders [{code, total_cents, name}].
export function matchPayment(p, orders) {
  if (p.code) {
    const o = orders.find((x) => x.code === p.code);
    if (!o) return { status: 'unmatched', note: 'Code ' + p.code + ' is not an open order.' };
    if (o.total_cents !== p.amount_cents) return { status: 'unmatched', order_code: o.code, note: 'Amount ' + fmt(p.amount_cents) + ' does not match order total ' + fmt(o.total_cents) + '.' };
    return { status: 'matched', order_code: o.code, note: 'Matched by memo code.' };
  }
  const norm = (s) => String(s || '').toLowerCase().replace(/[^a-z]/g, '');
  const byAmount = orders.filter((o) => o.total_cents === p.amount_cents);
  const byName = byAmount.filter((o) => p.sender && norm(o.name) === norm(p.sender));
  if (byName.length === 1) return { status: 'matched', order_code: byName[0].code, note: 'No code in memo; matched by sender name and amount.' };
  if (byAmount.length === 1 && !p.sender) return { status: 'unmatched', order_code: byAmount[0].code, note: 'No code in memo; one open order has this amount. Check and confirm.' };
  return { status: 'unmatched', note: 'No order code in the memo. Match it by hand.' };
}

const fmt = (c) => '$' + (c / 100).toFixed(2);
