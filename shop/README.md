# BloomPrint shop (bloomprint.org/shop)

The BloomPrint clothing shop. It is a copy of the Wadadli.shop code (github.com/JHughes2511/wadadli-shop),
restyled in BloomPrint's colours, font and logos, and moved to live under `/shop` on bloomprint.org.
It costs $0 a month: Cloudflare Pages Functions + a D1 database, with Zelle payments matched
automatically from bank alert emails. Its data is separate from the BloomPrint app's.

## What's where

```
mobile/public/shop/        the shop's pages (copied into the site build as /shop)
  index.html               page template
  js/app.js                storefront: home, shop, product pages, bag, checkout, orders, Bloom Points
  admin/                   admin portal at bloomprint.org/shop/admin/
  img/                     product shots, photos, logos
  data/                    starting catalog, used only if the database isn't connected
mobile/functions/shop/     tiny files that point Cloudflare at the backend (see "Functions" below)
functions/shop/            the same tiny files, for a Pages project built from the repo root
shop/pages.js              serves the shop page for /shop page addresses (refresh and shared links)
mobile/public/_routes.json /shop/* runs through Functions, except img, js, css, data and admin
shop/api.js                the backend: all /shop/api requests
shop/media.js              serves photos uploaded in the admin
shop/lib/                  pricing, Zelle alert reader, database helpers, email, Shippo
shop/db/schema.sql         database tables
shop/db/seed.sql           starting products and settings (generated from scripts/catalog.mjs)
shop/email-worker/         Cloudflare Email Worker that reads Zelle alerts
shop/tests/                automated tests: `cd shop && npm test`
shop/assets/source/        the original files the owner sent (mockups, logos, art, photos)
```

Addresses: `/shop`, `/shop/tees`, `/shop/product/<key>`, `/shop/checkout`, `/shop/order/<code>/<token>`,
`/shop/diary`, `/shop/community`, `/shop/favorites`, admin at `/shop/admin/`.
Order codes look like `BLM-1042`. Cookies are limited to `/shop`.

## Setup in Cloudflare (one time)

All of this is in the Cloudflare dashboard, on the Pages project that serves bloomprint.org.

### 1. Check where Functions go

**Workers & Pages → (the bloomprint.org project) → Settings → Build**. Look at **Root directory**.
- If it says `mobile`, Cloudflare uses `mobile/functions/`.
- If it is empty (the repo root), Cloudflare uses `functions/`.

Both are in the repo, so nothing needs changing. After the next deploy, the project's
**Functions** tab should list `/shop/api/*` and `/shop/*`.

### 2. Create the database

**Storage & Databases → D1 → Create** → name it `bloomprint-shop`. Open it → **Console**, paste the
whole of `shop/db/console-setup.sql` and run it. That creates the tables and loads the 8 tees and
starting settings.

### 3. Connect it to the site

In the Pages project: **Settings → Bindings → Add → D1 database**. Variable name `DB`, database
`bloomprint-shop`. Add it for Production (and Preview if you use previews).

### 4. Add the secrets

In the Pages project: **Settings → Variables and Secrets**. Add these as **Secrets**:

| Name | What to put |
|---|---|
| `ADMIN_PASSWORD` | the password for bloomprint.org/shop/admin |
| `SESSION_SECRET` | any long random text (40 random letters and numbers) |
| `ZELLE_INGEST_SECRET` | another long random text; the email worker uses the same one |

Redeploy (push any commit, or **Deployments → Retry deployment**), then open
bloomprint.org/shop/admin/ and sign in.

### 5. Shop settings (admin → Settings)

- Zelle email or phone for BloomPrint's account. **Checkout stays closed until this is set.**
- Shipping price (placeholder $8), free-shipping threshold, sales tax (placeholder 0%).
- Pickup: on, with a placeholder note. Replace the note with the pickup location.
- Ship-from address (private; only used for shipping labels).
- Prices: every tee starts at $60. Change them in **Products**.

### 6. Zelle auto-matching, emails, labels, photo uploads (optional)

These work the same as on Wadadli.shop. See that repo's README steps 4–7, with these differences:
- The email worker is in `shop/email-worker/` and posts to `https://bloomprint.org/shop/api/zelle/ingest`.
  It needs its own name (`bloomprint-zelle`) and an address on a domain that is on Cloudflare,
  e.g. `pay@bloomprint.org`. The bank alerts must be from BloomPrint's Zelle account.
- Sign-in codes and order emails: `RESEND_API_KEY`, `MAIL_FROM` (e.g. `BloomPrint <hello@bloomprint.org>`).
- Photo uploads: an R2 bucket bound as `IMAGES`; photos are served from `/shop/media/…`.

## Changing the catalog

After launch, products live in the database and are edited in the admin. `shop/scripts/catalog.mjs`
is only the starting catalog: after changing it run `cd shop && npm run data`, which rewrites
`mobile/public/shop/data/*.json`, `db/seed.sql` and `db/console-setup.sql`.

## Working on the code

```
cd shop && npm test        # backend tests (Node's built-in SQLite stands in for D1)
```

Never commit `.dev.vars`, API keys or customer data.
