// Lets the app open without a network. Audio isn't handled here: downloaded episodes live in
// IndexedDB (src/lib/downloads.svelte.ts), which spares us answering Safari's range requests.
const CACHE = 'shell';

async function store(request, response) {
  if (response.ok) await (await caches.open(CACHE)).put(request, response.clone());
  return response;
}

self.addEventListener('install', (event) => {
  // The page that installs us loaded its scripts before we existed: fetch them again.
  event.waitUntil(
    fetch('/').then(async (response) => {
      const assets = (await response.clone().text()).match(/\/assets\/[^"]+/g) ?? [];
      await store('/', response);
      await (await caches.open(CACHE)).addAll(assets);
      await self.skipWaiting();
    }),
  );
});

self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== location.origin) return;
  if (request.mode === 'navigate' && !url.pathname.startsWith('/auth/')) {
    // Every page is the same index.html.
    event.respondWith(
      fetch(request)
        .then((response) => store('/', response))
        .catch(() => caches.match('/')),
    );
  } else if (url.pathname.startsWith('/assets/')) {
    // Their names change with their content.
    event.respondWith(
      caches.match(request).then((hit) => hit ?? fetch(request).then((response) => store(request, response))),
    );
  }
});
