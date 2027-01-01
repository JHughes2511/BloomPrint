// Display currencies. Prices are always set and charged in US dollars; other currencies are
// shown as estimates so visitors abroad can see roughly what they'll pay.
// Rates come from Frankfurter (free, European Central Bank data, no API key), refreshed every
// few hours. If that's down, the fallback rates below are used.

// code: [symbol, fallback rate per US dollar, decimals, label]
export const CURRENCIES = {
  USD: ['$', 1, 2, 'US / $'],
  CAD: ['CA$', 1.38, 2, 'Canada / CA$'],
  EUR: ['€', 0.86, 2, 'Euro / €'],
  GBP: ['£', 0.75, 2, 'UK / £'],
  AUD: ['A$', 1.52, 2, 'Australia / A$'],
  JPY: ['¥', 155, 0, 'Japan / ¥'],
  CHF: ['CHF ', 0.80, 2, 'Switzerland / CHF'],
  XCD: ['EC$', 2.70, 2, 'Eastern Caribbean / EC$'],
  BBD: ['Bds$', 2.00, 2, 'Barbados / Bds$']
};
// Fixed to the US dollar by their central banks, so no lookup is needed.
const PEGGED = { USD: 1, XCD: 2.70, BBD: 2.00 };

const BY_COUNTRY = {
  CA: 'CAD', GB: 'GBP', GG: 'GBP', JE: 'GBP', IM: 'GBP', AU: 'AUD', JP: 'JPY', CH: 'CHF', LI: 'CHF', BB: 'BBD',
  // Eastern Caribbean dollar
  AG: 'XCD', AI: 'XCD', DM: 'XCD', GD: 'XCD', KN: 'XCD', LC: 'XCD', MS: 'XCD', VC: 'XCD'
};
// Euro area, plus places that use the euro.
for (const c of ['AT', 'BE', 'BG', 'HR', 'CY', 'EE', 'FI', 'FR', 'DE', 'GR', 'IE', 'IT', 'LV', 'LT', 'LU', 'MT', 'NL', 'PT', 'SK', 'SI', 'ES',
  'AD', 'MC', 'SM', 'VA', 'ME', 'XK', 'GP', 'MQ', 'GF', 'RE', 'YT', 'PM', 'BL', 'MF']) BY_COUNTRY[c] = 'EUR';

// Country code (from Cloudflare) -> display currency. Anywhere not listed sees US dollars.
export function currencyFor(country) {
  return BY_COUNTRY[String(country || '').toUpperCase()] || 'USD';
}

export function fallbackRates() {
  const out = {}; for (const [k, v] of Object.entries(CURRENCIES)) out[k] = v[1]; return out;
}

const FLOATING = Object.keys(CURRENCIES).filter((k) => !(k in PEGGED));
const RATES_URL = 'https://api.frankfurter.app/latest?from=USD&to=' + FLOATING.join(',');

// Returns { rates, live }. Uses the Workers cache so the rate service is asked at most every few hours.
export async function getRates({ fetchFn = fetch, cache = globalThis.caches && globalThis.caches.default } = {}) {
  const key = 'https://bloomprint-shop.internal/rates-v1';
  if (cache) {
    try { const hit = await cache.match(key); if (hit) return await hit.json(); } catch (e) {}
  }
  const rates = Object.assign(fallbackRates(), PEGGED);
  let live = false;
  try {
    const r = await fetchFn(RATES_URL, { headers: { accept: 'application/json' } });
    if (r.ok) {
      const j = await r.json();
      for (const k of FLOATING) { const v = Number(j.rates && j.rates[k]); if (v > 0) { rates[k] = v; live = true; } }
    }
  } catch (e) {}
  const out = { rates, live };
  if (cache) {
    try {
      await cache.put(key, new Response(JSON.stringify(out), { headers: { 'content-type': 'application/json', 'cache-control': 'max-age=' + (live ? 21600 : 600) } }));
    } catch (e) {}
  }
  return out;
}
