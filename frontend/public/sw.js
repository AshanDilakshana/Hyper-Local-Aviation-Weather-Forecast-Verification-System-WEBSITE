// Department of Meteorology, Sri Lanka — MET Aviation PWA Service Worker
// Enables Desktop & Mobile App installation while keeping live weather/API data always fresh.

const CACHE_NAME = 'met-aviation-shell-v2';
const SHELL_ASSETS = [
  '/',
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  // Never cache live API endpoints, generated PDF documents, or external NOAA feeds
  const isApiOrDynamic =
    url.origin !== self.location.origin ||
    url.pathname.startsWith('/auth') ||
    url.pathname.startsWith('/live-metrology') ||
    url.pathname.startsWith('/forecasts') ||
    url.pathname.startsWith('/pilot/') ||
    url.pathname.startsWith('/admin/') ||
    url.pathname.startsWith('/logs') ||
    url.pathname.startsWith('/chat') ||
    url.pathname.startsWith('/ws') ||
    url.pathname.startsWith('/api/') ||
    url.pathname.startsWith('/documents/') ||
    url.pathname.startsWith('/health');

  if (isApiOrDynamic) {
    return;
  }

  // Network-first with cache fallback for app shell & static assets
  event.respondWith(
    fetch(request)
      .then((response) => {
        if (response && response.status === 200 && response.type === 'basic') {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone)).catch(() => {});
        }
        return response;
      })
      .catch(() => caches.match(request))
  );
});
