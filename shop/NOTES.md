# Notes for working on the shop

- Copied from the Wadadli.shop repo (JHughes2511/wadadli-shop) on Jan 1, 2027, and moved under
  `/shop` on bloomprint.org. Keep it working the same way as Wadadli.shop; the owner wants the
  two shops to match, in BloomPrint's style.
- **$0 a month.** Cloudflare Pages Functions + D1; Zelle only, matched from forwarded bank alerts by
  order code (`BLM-1001`) plus exact amount. No card processing.
- Everything lives under `/shop`: pages in `mobile/public/shop`, API at `/shop/api`, cookies on Path=/shop,
  browser storage keys start with `bpshop:`. Don't add anything at the site root: the rest of
  bloomprint.org is the app.
- Template syntax in `index.html`: `{{holes}}`, `<sc-if value>`, `<sc-for list as>`, `onClick="{{ fn }}"`;
  every value comes from `App.renderVals()` in `js/app.js`.
- BloomPrint style: background #F7F2EA, ink #16242E, accent (buttons) #1F6F9B, dark sections #0C2331,
  tiles #EFE8DC, lines #E1D9CA, font Hanken Grotesk (800 for headings). Same tokens as
  `mobile/src/theme/tokens.ts` (light theme).
- Categories: only T-Shirts for now. Hoodies and hats come later: add the key to `CATS` in `js/app.js`,
  plus `catNames`/`descs`, and set products' category in the admin.
- Products named `Name, Colour` that share a Name show as colour choices (Game So Sweet, Bloomberry Jam).
- When replacing a picture, save it under a new file name and update the path in the admin. Cloudflare tells
  browsers to keep pictures for 4 hours (max-age=14400, an account setting that overrides _headers), so a
  picture replaced under the same name keeps showing the old version.
- Tests: `cd shop && npm test` after every backend change.

## Placeholders the owner still has to set (admin → Settings / Products)
- Zelle email or phone (different account from Wadadli). Checkout is closed until it's set.
- Prices: all tees $60, the same as Wadadli's oversized tees, until the owner sets them.
- Pickup location (note says "to be announced").
- Shipping price ($8), free-shipping threshold, sales tax (0%), ship-from address.
- Tee details copied from Wadadli's Julie Mango tee (Made in Portugal, 100% organic cotton, 10.4oz):
  confirm they are true for BloomPrint's blanks.
