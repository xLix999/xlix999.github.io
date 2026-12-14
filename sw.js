/* xLixDex – Offline-Speicher. App-Dateien werden zwischengespeichert; neue Versionen kommen automatisch (zuerst Netz, sonst Speicher). */
const CACHE = 'xlixdex-v1';
const CORE = ['./', 'index.html', 'manifest.webmanifest', 'icon-180.png', 'icon-192.png', 'icon-512.png'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(CORE)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET' || url.origin !== self.location.origin) return; /* APIs, Bilder, Firebase: nicht anfassen */
  const isPage = req.mode === 'navigate' || /\/(index\.html)?$/.test(url.pathname);
  if (isPage || /\.json$/.test(url.pathname)){
    /* zuerst aus dem Netz (damit Updates sofort ankommen), ohne Netz aus dem Speicher */
    e.respondWith(fetch(req).then(r => { if (r.ok){ const cp = r.clone(); caches.open(CACHE).then(c => c.put(isPage ? 'index.html' : req, cp)); } return r; })
      .catch(() => caches.match(isPage ? 'index.html' : req).then(r => r || caches.match('./'))));
    return;
  }
  e.respondWith(caches.match(req).then(r => r || fetch(req).then(n => { if (n.ok){ const cp = n.clone(); caches.open(CACHE).then(c => c.put(req, cp)); } return n; })));
});
