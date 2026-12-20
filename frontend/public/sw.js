/* RecoverIQ app-shell service worker (production builds only).
 * Never caches API responses, Authorization requests, or cross-origin traffic.
 */

const CACHE_VERSION = '__CACHE_VERSION__';
const CACHE_NAME = `recoveriq-shell-${CACHE_VERSION}`;
const PRECACHE_URLS = __PRECACHE_URLS__;

const STATIC_PREFIXES = ['/assets/', '/icons/'];
const STATIC_EXACT = new Set(['/', '/index.html', '/manifest.webmanifest', '/favicon.ico']);
const API_PREFIXES = [
  '/api/',
  '/auth/',
  '/sync/',
  '/cases/',
  '/allocation/',
  '/config/',
  '/dashboard/',
  '/manager/',
  '/audit/',
  '/nudges/',
  '/payments/',
  '/promises/',
  '/disputes/',
  '/notes/',
  '/escalations/',
  '/mock-gateway/',
  '/webhooks/',
];

function isStaticAsset(pathname) {
  if (STATIC_EXACT.has(pathname)) return true;
  return STATIC_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

function isApiPath(pathname) {
  return API_PREFIXES.some((prefix) => pathname.startsWith(prefix));
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith('recoveriq-shell-') && key !== CACHE_NAME)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  if (request.headers.has('authorization')) return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // SPA navigation routes (e.g. /agent, /agent/cases/1, /agent/sync):
  // network-first, falling back to the cached static /index.html shell offline.
  if (request.mode === 'navigate') {
    event.respondWith(
      fetch(request).catch(async () => {
        const cached =
          (await caches.match('/index.html')) || (await caches.match('/'));
        return cached || Response.error();
      }),
    );
    return;
  }

  // Never intercept or cache API requests.
  if (isApiPath(url.pathname)) return;
  if (!isStaticAsset(url.pathname)) return;

  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        const cacheControl = response.headers.get('cache-control') || '';
        if (
          response &&
          response.ok &&
          response.type === 'basic' &&
          !/no-store/i.test(cacheControl)
        ) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      });
    }),
  );
});
