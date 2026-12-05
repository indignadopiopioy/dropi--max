const C = "dropimax-v2";
self.addEventListener("install", e => e.waitUntil(caches.open(C).then(c => c.addAll(["/", "/static/styles.css", "/static/app.js", "/static/logo.svg"]))));
self.addEventListener("fetch", e => {
  if (e.request.url.includes("/api/")) return;  // los datos siempre en vivo
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
