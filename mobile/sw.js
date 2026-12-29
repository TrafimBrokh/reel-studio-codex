importScripts('./reference-store.js');
// Cache only this version of the application shell. Never cache user media or unrelated pages.
const prefix = 'reel-mobile:' + self.registration.scope + ':';
const cache = prefix + '9';
const shell = ['./','index.html','mobile.css','mobile.mjs','assist.mjs','handoff.mjs','cues.mjs','voice.mjs','drafts.mjs','references.mjs','reference-store.js','model.mjs','movie.mjs','app.webmanifest',
  'coast.svg','icon-192.png','icon-512.png'].map(file => new URL(file, self.registration.scope).href);

self.addEventListener('install', event => {
  event.waitUntil(caches.open(cache).then(store => store.addAll(shell)));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith(prefix) && key !== cache)
    .map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
async function receive(request) {
  const target = new URL('./', self.registration.scope);
  try {
    if (request.mode !== 'navigate' || request.headers.get('Sec-Fetch-Site') === 'cross-site' ||
        +request.headers.get('Content-Length') > 513 * 1024 ** 2) throw Error();
    await ReelReferences.save(await request.formData());
    target.hash = 'references';
  } catch { target.hash = 'reference-error'; }
  return Response.redirect(target.href, 303);
}

self.addEventListener('fetch', event => {
  if (event.request.method === 'POST' &&
      event.request.url === new URL('./receive-reference', self.registration.scope).href) {
    event.respondWith(receive(event.request));
    return;
  }
  if (event.request.method !== 'GET' || !shell.includes(event.request.url)) return;
  event.respondWith(caches.open(cache).then(store => store.match(event.request))
    .then(hit => hit || fetch(event.request)));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(self.clients.matchAll({type:'window'}).then(windows => {
    const current = windows.find(client => client.url.startsWith(self.registration.scope));
    return current ? current.focus() : self.clients.openWindow(self.registration.scope);
  }));
});
