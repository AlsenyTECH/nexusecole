/* NexusEcole : l'application reste ouvrable sans réseau.
 * - pages : réseau d'abord, sinon la dernière version de l'application gardée ;
 * - /assets (fichiers versionnés) : cache d'abord ;
 * - /api : jamais mis en cache ici (données personnelles) — l'application garde elle-même, dans l'onglet,
 *   les dernières réponses utiles et met les saisies en file d'attente. */
const VERSION = "nexus-v2";
const COQUILLE = "/index.html";

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll([COQUILLE, "/favicon.svg", "/manifest.webmanifest"])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((cles) => Promise.all(cles.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/interne/")) return;

  if (req.mode === "navigate") {
    e.respondWith(fetch(req).then((r) => {
      if (r.ok) { const copie = r.clone(); caches.open(VERSION).then((c) => c.put(COQUILLE, copie)); }
      return r;
    }).catch(() => caches.match(COQUILLE)));
    return;
  }
  if (url.pathname.startsWith("/assets/")) {
    e.respondWith(caches.match(req).then((trouve) => trouve || fetch(req).then((r) => {
      if (r.ok) { const copie = r.clone(); caches.open(VERSION).then((c) => c.put(req, copie)); }
      return r;
    })));
    return;
  }
  e.respondWith(caches.match(req).then((trouve) => {
    const reseau = fetch(req).then((r) => {
      if (r.ok) { const copie = r.clone(); caches.open(VERSION).then((c) => c.put(req, copie)); }
      return r;
    }).catch(() => trouve);
    return trouve || reseau;
  }));
});

/* Notifications de l'école (sortie, infirmerie, absence…) : le message arrive chiffré, lisible par ce seul appareil. */
self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { texte: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.titre || "Message de l'école", {
    body: d.texte || "", icon: "/icone-192.png", badge: "/icone-192.png", data: { url: d.url || "/" },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((fenetres) => {
    const ouverte = fenetres.find((f) => "focus" in f);
    return ouverte ? ouverte.focus() : self.clients.openWindow(url);
  }));
});
