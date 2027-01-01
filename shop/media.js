// Serves photos uploaded in the admin portal from the IMAGES (R2) bucket.
export async function onRequestGet({ env, params }) {
  if (!env.IMAGES) return new Response('Not found', { status: 404 });
  const key = [].concat(params.path || []).join('/');
  const obj = await env.IMAGES.get(key);
  if (!obj) return new Response('Not found', { status: 404 });
  const h = new Headers();
  obj.writeHttpMetadata(h);
  h.set('etag', obj.httpEtag);
  if (!h.get('cache-control')) h.set('cache-control', 'public, max-age=31536000, immutable');
  return new Response(obj.body, { headers: h });
}
