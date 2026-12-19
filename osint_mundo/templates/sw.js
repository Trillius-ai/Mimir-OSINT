/* Offline shell and last known aggregate state. No external tiles or private
   credentials are cached. Requires HTTPS or localhost. */
const CACHE = 'mimir-offline-v1';
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.add('/')));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('mimir-offline-') && k !== CACHE).map(k => caches.delete(k)))));
});
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin ||
      !['/', '/index.html', '/api'].includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const response = await fetch(event.request);
      if (response.ok && url.pathname === '/api') {
        const data = await response.clone().json();
        for (const key of ['mil','mil_tracks','ships','ship_tracks','flights_lisbon','war_events']) delete data[key];
        await cache.put('/api', new Response(JSON.stringify(data), {headers:{'Content-Type':'application/json'}}));
      } else if (response.ok) await cache.put('/', response.clone());
      return response;
    } catch (e) {
      const saved = await cache.match(url.pathname === '/api' ? '/api' : '/');
      if (!saved) return Response.error();
      if (url.pathname !== '/api') return saved;
      const data = await saved.json();
      data.offline = true;
      return new Response(JSON.stringify(data), {headers:{'Content-Type':'application/json'}});
    }
  })());
});
