// Cloudflare Email Worker: receives the Chase "You received money with Zelle" alerts that
// Gmail forwards to pay@bloomprint.org (or whichever address you route here), reads the
// payment, and sends it to the shop's API, which marks the matching order paid.
//
// Safety: only alerts that really came from the bank are accepted. The email must be
// DKIM-signed by an allowed domain (default chase.com). Gmail's auto-forward keeps the
// bank's signature, so forwarded alerts pass; a look-alike email sent by anyone else fails.
import PostalMime from 'postal-mime';
import { parseZelleEmail } from '../lib/zelle.js';

export default {
  async email(message, env) {
    const raw = await new Response(message.raw).arrayBuffer();
    const mail = await PostalMime.parse(raw);
    const allowed = String(env.ALLOWED_DOMAINS || 'chase.com').split(',').map((s) => s.trim().toLowerCase()).filter(Boolean);
    const auth = (mail.headers || []).filter((h) => /authentication-results/i.test(h.key)).map((h) => h.value.toLowerCase()).join(' ');
    const dkimOk = allowed.some((d) => new RegExp('dkim=pass[^;]*header\\.(d|i)=@?([a-z0-9-]+\\.)*' + d.replace(/\./g, '\\.')).test(auth));
    const fromDomain = ((mail.from && mail.from.address) || '').split('@')[1] || '';
    const fromOk = allowed.some((d) => fromDomain.toLowerCase() === d || fromDomain.toLowerCase().endsWith('.' + d));
    const requireDkim = String(env.REQUIRE_DKIM || 'true') !== 'false';

    if (env.FORWARD_TO) { try { await message.forward(env.FORWARD_TO); } catch (e) { console.log('forward failed', e.message); } }

    if (!fromOk || (requireDkim && !dkimOk)) {
      console.log('Rejected: not a verified bank alert', { from: mail.from && mail.from.address, dkimOk });
      return;
    }
    const parsed = parseZelleEmail((mail.subject || '') + '\n' + (mail.text || '') + '\n' + (mail.html || ''));
    if (!parsed) { console.log('Not a Zelle payment email:', mail.subject); return; }

    const r = await fetch(env.SHOP_URL.replace(/\/$/, '') + '/shop/api/zelle/ingest', {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-ingest-secret': env.ZELLE_INGEST_SECRET },
      body: JSON.stringify({ parsed })
    });
    console.log('Ingest', r.status, await r.text());
  }
};
