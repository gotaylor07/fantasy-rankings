// Service worker: makes the site installable and lets it open offline.
//
// Network first for the site's own files, so the daily update always shows when online;
// the last copy fetched is kept and served only when the network fails. Requests to other
// sites (ESPN, Sleeper, fonts, player photos) are left alone.
const CACHE = 'fantasy-rankings-v2';

// Both pages are saved at install, since the visit that installs the worker loaded before it ran.
const PAGES = ['./', 'basketball.html'];

self.addEventListener('install', event => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then(c => Promise.all(PAGES.map(p => c.add(p).catch(() => {})))));
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== self.location.origin) return;
  event.respondWith((async () => {
    try {
      const res = await fetch(req);
      if (res.ok) {
        const copy = res.clone();
        event.waitUntil(caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {}));
      }
      return res;
    } catch (err) {
      const hit = await caches.match(req, {ignoreSearch: true});
      if (hit) return hit;
      throw err;
    }
  })());
});
