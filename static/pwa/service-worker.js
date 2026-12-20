"use strict";

const CACHE_NAME = "stridelease-static-v5";
const STATIC_ASSETS = [
  "/static/core/fonts.css",
  "/static/core/style.css",
  "/static/core/dark.css",
  "/static/core/fonts/inter-latin-wght-normal.woff2",
  "/static/core/fonts/manrope-latin-wght-normal.woff2",
  "/static/core/app.js",
  "/static/pwa/icon-192.png",
  "/static/core/brand/logo-lockup-sm-color.png",
  "/static/core/brand/logo-lockup-sm-white.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(STATIC_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key.startsWith("stridelease-static-") && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  // Never cache authenticated HTML, API responses, forms, or non-GET requests.
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (!url.pathname.startsWith("/static/")) return;

  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        if (response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      });
    })
  );
});
