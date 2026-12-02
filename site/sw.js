// Network first: every page and file comes fresh from the site (revalidated, so an unchanged file
// costs only a 304), and the saved copy is used only when the network fails, for example offline.
const PREFIX = "zeus-site-";
const CACHE = PREFIX + "v1";
const SCOPE = new URL("./", self.location).pathname;
const OFFLINE = ["./", "style.css", "manifest.webmanifest", "icons/icon-192.png"];

self.addEventListener("install", (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then((c) => Promise.all(OFFLINE.map((u) => c.add(u).catch(() => {})))));
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter((n) => n.startsWith(PREFIX) && n !== CACHE).map((n) => caches.delete(n)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET" || req.headers.has("range")) return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || !url.pathname.startsWith(SCOPE)) return;
  event.respondWith(networkFirst(event, req));
});

async function networkFirst(event, req) {
  const fresh = req.mode === "navigate"
    ? new Request(req.url, { cache: "no-cache", credentials: "include", redirect: "manual" })
    : new Request(req, { cache: "no-cache" });
  try {
    const res = await fetch(fresh);
    if (res.ok && res.type === "basic") {
      const copy = res.clone();
      event.waitUntil(caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {}));
    }
    return res;
  } catch (err) {
    const hit = await caches.match(req, { ignoreSearch: req.mode === "navigate" });
    if (hit) return hit;
    // A page never opened before: go to the saved home page (a redirect, so its relative links still work).
    if (req.mode === "navigate" && (await caches.match(SCOPE))) return Response.redirect(SCOPE, 302);
    throw err;
  }
}
