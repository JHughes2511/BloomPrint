// Small helpers shared by every admin page.
export const esc = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
export const usd = (c) => '$' + ((c || 0) / 100).toFixed(2);
export const dollarsToCents = (v) => Math.round(parseFloat(String(v).replace(/[^0-9.]/g, '')) * 100) || 0;
export const short = (s, n = 140) => { s = String(s || ''); return s.length > n ? s.slice(0, n).trimEnd() + '…' : s; };
export const today = () => new Date().toLocaleDateString('en-CA');

// The database keeps times in UTC ("2026-12-29 20:55:00"); dates people type are plain days ("2026-12-29").
export const toDate = (v) => { v = String(v || ''); return /^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + 'T00:00:00') : v ? new Date(v.replace(' ', 'T') + (/[zZ]$/.test(v) ? '' : 'Z')) : new Date(NaN); };
export const dayOf = (v) => (/^\d{4}-\d{2}-\d{2}$/.test(v) ? v : toDate(v).toLocaleDateString('en-CA'));
// Whole days from today: 0 today, negative in the past.
export const daysAway = (v) => Math.round((toDate(dayOf(v)) - toDate(today())) / 86400000);
export function when(v) {
  if (!v || isNaN(toDate(v))) return '';
  const n = daysAway(v);
  if (n === 0) return 'Today'; if (n === -1) return 'Yesterday'; if (n === 1) return 'Tomorrow';
  if (n < 0 && n > -7) return -n + ' days ago'; if (n > 0 && n < 7) return 'In ' + n + ' days';
  const d = toDate(v); return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: 'numeric' }) });
}

// The same, for the middle of a sentence: "due tomorrow", "due Jan 5".
export const whenIn = (v) => when(v).replace(/^(Today|Yesterday|Tomorrow|In)\b/, (w) => w.toLowerCase());

export function toast(msg, label, onClick) {
  document.querySelectorAll('.toast').forEach((x) => x.remove());
  const t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = msg;
  if (label) { const b = document.createElement('button'); b.textContent = label; b.onclick = () => { t.remove(); onClick(); }; t.appendChild(b); }
  document.body.appendChild(t); setTimeout(() => t.remove(), label ? 6000 : 3200);
}
// Runs a click action once, with the button off while it works, and shows any problem as a message.
export const run = (fn) => async (e) => { const b = e && e.currentTarget; if (b) b.disabled = true; try { await fn(e); } catch (err) { toast(err.message); } if (b && document.body.contains(b)) b.disabled = false; };
// A row of filter buttons: [[value, label, count, colour]].
export const chips = (name, list, cur) => `<div class="chips" role="group">${list.map(([k, l, n, tone]) => `<button data-${name}="${esc(k)}" class="${cur === k ? 'on' : ''}" aria-pressed="${cur === k}">${tone ? `<i class="tone ${tone}"></i>` : ''}${esc(l)}${n == null ? '' : ` <span>${n}</span>`}</button>`).join('')}</div>`;
