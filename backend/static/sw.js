const CACHE_NAME = "hms-shell-v9";

const ASSETS = [
  "/",
  "/static/app.js",
  "/static/main.css",
  "/static/manifest.json",
  "/static/components/admin.js",
  "/static/components/doctor.js",
  "/static/components/patient.js",
];

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(ASSETS))
  );
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(
        keys
          .filter(k => k !== CACHE_NAME)
          .map(k => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
});

// cache-first for known static assets, network-first for others
self.addEventListener("fetch", event => {
  const req = event.request;

  // Don’t mess with non-GET (POST/PUT for APIs, etc.)
  if (req.method !== "GET") {
    return;
  }

  const url = new URL(req.url);

  // STATIC SHELL: cache-first for ASSETS
  const isStaticAsset =
    url.origin === self.location.origin &&
    ASSETS.includes(url.pathname);

  if (isStaticAsset) {
    event.respondWith(
      caches.match(req).then(cached => cached || fetch(req))
    );
    return;
  }

  // Everything else: network-first with cache fallback (optional)
  event.respondWith(
    fetch(req).catch(() => caches.match(req))
  );
});
