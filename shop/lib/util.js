export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), { status, headers: Object.assign({ 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' }, headers) });
export const bad = (error, status = 400) => json({ error }, status);

export const parseJSON = (s, d) => { try { return JSON.parse(s); } catch (e) { return d; } };
export const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
export const normEmail = (e) => String(e || '').trim().toLowerCase();
export const clean = (s, max = 200) => String(s == null ? '' : s).replace(/[\u0000-\u001f]/g, ' ').trim().slice(0, max);

export function cookies(req) {
  const out = {};
  (req.headers.get('cookie') || '').split(/;\s*/).forEach((c) => { const i = c.indexOf('='); if (i > 0) out[c.slice(0, i)] = decodeURIComponent(c.slice(i + 1)); });
  return out;
}
export const setCookie = (name, value, maxAge, path = '/') =>
  `${name}=${encodeURIComponent(value)}; Path=${path}; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;

export function randomToken(bytes = 24) {
  const a = new Uint8Array(bytes); crypto.getRandomValues(a);
  return Array.from(a, (b) => b.toString(16).padStart(2, '0')).join('');
}
export function randomDigits(n) {
  const a = new Uint32Array(n); crypto.getRandomValues(a);
  return Array.from(a, (x) => String(x % 10)).join('');
}
export async function sha256(s) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return Array.from(new Uint8Array(d), (b) => b.toString(16).padStart(2, '0')).join('');
}
async function hmacKey(secret) {
  return crypto.subtle.importKey('raw', new TextEncoder().encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign', 'verify']);
}
export async function sign(value, secret) {
  const sig = await crypto.subtle.sign('HMAC', await hmacKey(secret), new TextEncoder().encode(value));
  return value + '.' + btoa(String.fromCharCode(...new Uint8Array(sig))).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
}
export async function unsign(signed, secret) {
  if (!signed || !secret) return null;
  const i = signed.lastIndexOf('.'); if (i < 0) return null;
  const value = signed.slice(0, i);
  return (await sign(value, secret)) === signed ? value : null;
}
// Constant-time-ish string compare for secrets.
export function same(a, b) {
  a = String(a || ''); b = String(b || '');
  if (!a || a.length !== b.length) return false;
  let r = 0; for (let i = 0; i < a.length; i++) r |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return r === 0;
}
export const usd = (c) => '$' + (c / 100).toFixed(2);
export const now = () => Math.floor(Date.now() / 1000);
