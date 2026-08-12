// RagaGuru service worker
// Strategy:
//  - HTML pages (navigations): NETWORK-FIRST. Always fetch the latest deploy;
//    fall back to cache only when offline. A page carries auth/Pro-gating UI,
//    so serving a stale HTML shell can show the wrong login/Pro state and hide
//    a fresh deploy for days. Freshness wins for documents.
//  - Icons / manifest: cache-first (static, safe to cache).
//  - Song/raga JSON: stale-while-revalidate.
//  - /api/, /auth/, /transcribe, /feedback, /identify, /lessons, /practice,
//    /usage, /check-note: NEVER cached — always network (auth/payment/Pro).

const SHELL_CACHE = 'ragaguru-shell-v3';
const DATA_CACHE  = 'ragaguru-data-v3';

const SHELL_ASSETS = [
  '/manifest.json',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
];

const NEVER_CACHE_PREFIXES = [
  '/api/', '/auth/', '/transcribe', '/feedback', '/identify',
  '/lessons', '/practice', '/usage', '/check-note',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_ASSETS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== DATA_CACHE)
          .map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

function isNeverCached(pathname) {
  return NEVER_CACHE_PREFIXES.some((p) => pathname.startsWith(p));
}

function isDataAsset(pathname) {
  return pathname.endsWith('.json') && pathname.includes('/static/');
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (isNeverCached(url.pathname)) return; // always network

  // HTML pages / navigations: NETWORK-FIRST so every deploy lands immediately.
  if (req.mode === 'navigate' || req.destination === 'document') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match(req).then((c) => c || caches.match('/')))
    );
    return;
  }

  if (isDataAsset(url.pathname)) {
    event.respondWith(
      caches.open(DATA_CACHE).then(async (cache) => {
        const cached = await cache.match(req);
        const network = fetch(req)
          .then((res) => { if (res && res.ok) cache.put(req, res.clone()); return res; })
          .catch(() => cached);
        return cached || network;
      })
    );
    return;
  }

  // other static assets (icons/manifest): cache-first
  event.respondWith(
    caches.match(req).then((cached) => cached || fetch(req).then((res) => {
      if (res && res.ok) {
        const copy = res.clone();
        caches.open(SHELL_CACHE).then((cache) => cache.put(req, copy)).catch(() => {});
      }
      return res;
    }))
  );
});
