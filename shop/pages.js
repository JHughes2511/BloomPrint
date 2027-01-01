// Serves the shop's page for its page addresses (/shop/tees, /shop/product/<key>, /shop/checkout,
// /shop/order/...), so refreshing or opening a shared link shows the shop instead of the app.
// A _redirects rule can't do this on Cloudflare Pages: pointing it at /shop/index.html is ignored,
// and pointing it at /shop/ also answers picture and script requests with the page.
// Pictures, scripts, styles, data and the admin are excluded in mobile/public/_routes.json, so
// they never reach this function; anything else with a file extension is passed through.
export async function onRequest({ request, env, next }) {
  const url = new URL(request.url);
  if (/\.[a-z0-9]+$/i.test(url.pathname)) return next();
  return env.ASSETS.fetch(new URL('/shop/', url), request);
}
