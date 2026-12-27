// Lets the till open without a connection. Pages hold no business data: that is loaded
// separately and kept in the browser's database, so only page frames and scripts are stored here.
const CACHE = "businessos-1";
const ASSETS = "/_next/static/";
const WAIT_MS = 6000;
const anyVariant = { ignoreVary: true, ignoreSearch: true };

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) if (name !== CACHE) await caches.delete(name);
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("message", (event) => {
  if (event.data?.type !== "prepare" || !event.source) return;
  const url = new URL(event.data.url, self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil(
    prepare(url.pathname, event.data.loaded ?? []).then(
      (stored) => stored && event.source.postMessage({ type: "prepared" }),
      () => undefined, // Without a connection there is nothing newer to store.
    ),
  );
});

/** Stores a page with every script and style it uses, then drops those of older versions. */
async function prepare(path, loaded) {
  const page = await fetch(path, { credentials: "same-origin", headers: { Accept: "text/html" } });
  if (!page.ok || page.redirected) return false;
  const cache = await caches.open(CACHE);
  const used = (html) => html.match(/\/_next\/static\/[^"'\\\s<>)]+/g) ?? [];
  const wanted = new Set(
    [...used(await page.clone().text()), ...loaded]
      .map((item) => new URL(item, self.location.origin))
      .filter((item) => item.origin === self.location.origin && item.pathname.startsWith(ASSETS))
      .map((item) => item.pathname),
  );
  for (const asset of wanted) {
    if (await cache.match(asset, anyVariant)) continue;
    const response = await fetch(asset);
    if (response.ok) await cache.put(asset, response);
  }
  // Last, so a stored page always has its scripts.
  await cache.put(path, page);

  const files = await cache.keys();
  for (const request of files) {
    if (new URL(request.url).pathname.startsWith(ASSETS)) continue;
    const other = await cache.match(request, anyVariant);
    for (const item of used(await other.text())) wanted.add(item.split("?")[0]);
  }
  for (const request of files) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith(ASSETS) && !wanted.has(pathname)) await cache.delete(request);
  }
  return true;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith(ASSETS)) event.respondWith(asset(request));
  else if (request.mode === "navigate") event.respondWith(page(request, url.pathname));
});

async function asset(request) {
  const cache = await caches.open(CACHE);
  const stored = await cache.match(request, anyVariant);
  if (stored) return stored;
  const response = await fetch(request);
  // These files never change: a new version has a new name.
  if (response.ok) await cache.put(request, response.clone());
  return response;
}

async function page(request, path) {
  const stored = await (await caches.open(CACHE)).match(path, anyVariant);
  const stop = new AbortController();
  // Only a page that can be shown from here is worth giving up on.
  const timer = stored && setTimeout(() => stop.abort(), WAIT_MS);
  try {
    const response = await fetch(request, { signal: stop.signal });
    if (response.status >= 502 && response.status <= 504) throw new Error("No server");
    return response;
  } catch {
    return stored ?? noConnection();
  } finally {
    clearTimeout(timer);
  }
}

async function noConnection() {
  const cache = await caches.open(CACHE);
  const tills = (await cache.keys())
    .map((request) => new URL(request.url).pathname)
    .filter((path) => /^\/o\/[0-9a-f-]+\/till$/.test(path));
  const links = tills.map((path) => `<p><a href="${path}">Open the till</a></p>`).join("");
  return new Response(
    `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>No connection · BusinessOS</title>
<body style="font:16px/1.5 system-ui;max-width:32rem;margin:15vh auto;padding:0 1.5rem">
<h1>No connection</h1><p>This page needs the internet. ${
      tills.length
        ? "You can still sell."
        : "Open the till once with a connection to sell without one."
    }</p>${links}</body></html>`,
    { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } },
  );
}
