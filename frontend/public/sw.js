/*
 * TapRide service worker: installability and static-asset caching only.
 *
 * The updated specification removed offline synchronisation, so this worker
 * never stores, queues or replays API requests or transactions. Requests to the
 * backend (any other origin, or /api on this origin) go straight to the
 * network; when the network is down they fail and the app shows "offline".
 */
const CACHE = 'tapride-static-v1';
const SHELL = ['/', '/index.html', '/manifest.webmanifest', '/logo.jpeg',
  '/icons/icon-192.png', '/icons/icon-512.png', '/icons/favicon-32.png'];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api')) return; // network only

  if (req.mode === 'navigate') {
    // Network first so users always get the latest build; cached shell when offline.
    event.respondWith(fetch(req).catch(() => caches.match('/index.html')));
    return;
  }
  if (url.pathname.startsWith('/assets/') || SHELL.includes(url.pathname)) {
    // Hashed build assets and icons: cache first.
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(req, copy));
        }
        return res;
      })),
    );
  }
});
