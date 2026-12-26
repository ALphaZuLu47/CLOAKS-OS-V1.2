// CLOAK phone app service worker: works offline, and shows notifications CLOAK sends.
const CACHE = 'cloak-app-v2', ROOT = self.registration.scope;
const SHELL = ['./', 'app.js', 'link.js', 'relays.js', 'secp256k1.js', 'jsqr.js', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png', 'mark.svg'];
// CLOAK writes addresses as /app/#tasks; here the app may live somewhere else
const here = u => new URL(String(u || '').replace(/^\/app\//, '') || './', ROOT).href;
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || !u.href.startsWith(ROOT)) return;     // API calls always go to CLOAK
  e.respondWith(fetch(e.request).then(r => { if (!r.ok) return r; const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match(ROOT))));
});
self.addEventListener('push', e => {
  let m = {}; try { m = e.data ? e.data.json() : {}; } catch (_) { m = { title: 'CLOAK', body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(m.title || 'CLOAK', { body: m.body || '', tag: m.tag || undefined, icon: here('icon-192.png'), badge: here('icon-192.png'), data: { url: here(m.url) } }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = here(e.notification.data && e.notification.data.url);
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(ws => {
    for (const w of ws) { if (w.url.startsWith(ROOT)) { w.navigate(url).catch(() => {}); return w.focus(); } }
    return self.clients.openWindow(url);
  }));
});
