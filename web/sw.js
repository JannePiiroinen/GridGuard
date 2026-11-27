// Keeps the field page on the phone, so it opens without a network.
// The page and its files come from the cache first; the API is never cached here (the page keeps
// its own task list and outbox).
const CACHE = "gridguard-field-v1";
const SHELL = [
  "field.html", "common.css", "config.js",
  "vendor/maplibre-gl.js", "vendor/maplibre-gl.css",
  "vendor/fonts/ibm-plex-sans-400.woff2", "vendor/fonts/ibm-plex-sans-600.woff2", "vendor/fonts/ibm-plex-mono-500.woff2",
];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  // Network first, so a new version arrives when online; the cache when the network is gone.
  event.respondWith(
    fetch(event.request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return res;
      })
      .catch(() => caches.match(event.request, { ignoreSearch: true })),
  );
});
