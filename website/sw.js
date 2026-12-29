/* Alpha Blockchain PWA service worker.
   - /api/* never cached (live chain + trade data must stay fresh)
   - navigations: network-first, cached page fallback, offline.html last resort
   - static assets: stale-while-revalidate */
const VERSION = "alpha-v1";
const CACHE = "alpha-static-" + VERSION;
const PAGE_CACHE = "alpha-pages-" + VERSION;
const PRECACHE = [
  "/manifest.json",
  "/offline.html",
  "/assets/site.css",
  "/assets/site.js",
  "/assets/icon-512.png",
  "/assets/favicon-192.png",
  "/assets/apple-touch-icon.png",
];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(
    caches.keys().then(keys => Promise.all(
      keys.filter(k => !k.endsWith(VERSION)).map(k => caches.delete(k))
    )).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  if (url.pathname.startsWith("/api/")) return;          // always live

  if (req.mode === "navigate") {
    e.respondWith(
      fetch(req).then(res => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(PAGE_CACHE).then(c => c.put(req, copy));
        }
        return res;
      }).catch(() =>
        caches.match(req).then(hit => hit || caches.match("/offline.html"))
      )
    );
    return;
  }

  // static asset — stale-while-revalidate
  e.respondWith(
    caches.match(req).then(hit => {
      const fresh = fetch(req).then(res => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then(c => c.put(req, copy));
        }
        return res;
      }).catch(() => hit);
      return hit || fresh;
    })
  );
});
