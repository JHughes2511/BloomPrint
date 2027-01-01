// bloomprint.org/shop/api/* — the shop's backend lives in /shop/api.js at the repo root.
// Cloudflare Pages only looks for functions/ in the project's root directory; this copy is
// for a Pages project whose root directory is `mobile`. /functions/shop has the same file
// for a project built from the repo root. Whichever one Cloudflare doesn't use is ignored.
export { onRequest } from '../../../../shop/api.js';
