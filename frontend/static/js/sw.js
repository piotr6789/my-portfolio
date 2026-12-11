/* Service worker: an installable app with an offline shell. Cached are the static assets, the offline
   page and the phone screen's shell (/m), which holds no figures: those are fetched by js/mobile.js
   and kept by the page itself. Pages with financial data are never stored here. The cache name
   carries the build version, so a deploy replaces the old cache. */
"use strict";
const CACHE = "myportfolio-__VERSION__";
const OFFLINE = "/offline";
const SHELL = "/m";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll([OFFLINE, SHELL])).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== location.origin) return;

  if (request.mode === "navigate" && url.pathname === SHELL) {
    /* the shell opens from the cache at once and is renewed in the background */
    event.respondWith(caches.open(CACHE).then(async (cache) => {
      const kept = await cache.match(SHELL);
      const fresh = fetch(SHELL).then((response) => {
        if (response.ok) cache.put(SHELL, response.clone());
        return response;
      }).catch(() => null);
      event.waitUntil(fresh);
      return kept || (await fresh) || caches.match(OFFLINE);
    }));
    return;
  }
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
    return;
  }
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then((hit) => hit || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
      }))
    );
  }
});
