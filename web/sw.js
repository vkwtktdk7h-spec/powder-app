// Service Worker: alles zuerst aus dem Netz, offline aus dem Cache (zuletzt geladene Daten).
const SHELL = 'shell-v10';
const DATA = 'data-v1';
const SHELL_FILES = ['./', 'index.html', 'app.js', 'karte.js', 'style.css', 'manifest.webmanifest', 'icon.svg', 'icon-192.png'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== SHELL && k !== DATA).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;
  if (url.pathname.includes('/data/') || url.pathname.includes('/gelaende/') || url.pathname.includes('/vendor/')) {
    // Netz zuerst, damit nie unnötig alte Werte gezeigt werden
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(DATA).then((c) => c.put(e.request, copy)); }
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })));
    return;
  }
  // App-Hülle: ebenfalls Netz zuerst und am Browser-Cache vorbei (GitHub Pages erlaubt sonst 10 min
  // Zwischenspeicher) – per ETag kostet das nur eine kurze Rückfrage. Offline aus dem Cache.
  const frisch = e.request.mode === 'navigate'
    ? new Request(e.request.url, { cache: 'no-cache', credentials: 'same-origin' })
    : new Request(e.request, { cache: 'no-cache' });
  e.respondWith(fetch(frisch).then((r) => {
    if (r.ok) { const copy = r.clone(); caches.open(SHELL).then((c) => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
