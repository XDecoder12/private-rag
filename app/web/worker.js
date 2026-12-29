// Never store pages, API responses, uploads or session data in Cache Storage.
self.addEventListener("fetch", event => {
  const {request} = event;
  if (request.mode !== "navigate" || request.method !== "GET" ||
      !request.url.startsWith(self.registration.scope)) return;
  event.respondWith(fetch(request).catch(() => new Response(`<!doctype html>
    <html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Private RAG</title>
    <body style="font:18px system-ui;color:#142f30;background:#f9faf6;margin:12%">
    <h1>Private RAG</h1><p>Cannot reach the central laptop. Check your Wi-Fi
    and make sure the host is online.</p><a href="/ui/">Try again</a></body></html>`,
    {status: 503, headers: {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}}
  )));
});
