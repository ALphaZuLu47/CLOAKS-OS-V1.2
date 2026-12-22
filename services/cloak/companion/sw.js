// CLOAK phone app service worker: works offline, and shows notifications CLOAK sends.
const CACHE = 'cloak-app-v1';
const SHELL = ['/app/', '/app/index.html', '/app/manifest.webmanifest', '/app/icon-192.png', '/app/icon-512.png', '/app/mark.svg'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.pathname.startsWith('/api/')) return;     // API calls always go to CLOAK
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match('/app/'))));
});
self.addEventListener('push', e => {
  let m = {}; try { m = e.data ? e.data.json() : {}; } catch (_) { m = { title: 'CLOAK', body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(m.title || 'CLOAK', { body: m.body || '', tag: m.tag || undefined, icon: '/app/icon-192.png', badge: '/app/icon-192.png', data: { url: m.url || '/app/' } }));
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || '/app/';
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(ws => {
    for (const w of ws) { if (w.url.includes('/app/')) { w.navigate(url); return w.focus(); } }
    return self.clients.openWindow(url);
  }));
});
