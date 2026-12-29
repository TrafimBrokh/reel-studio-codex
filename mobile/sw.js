// Cache only this version of the application shell. Never cache user media or unrelated pages.
const prefix = 'reel-mobile:' + self.registration.scope + ':';
const cache = prefix + '2';
const shell = ['./','index.html','mobile.css','mobile.mjs','model.mjs','movie.mjs','app.webmanifest',
  'coast.svg','icon-192.png','icon-512.png'].map(file => new URL(file, self.registration.scope).href);

self.addEventListener('install', event => {
  event.waitUntil(caches.open(cache).then(store => store.addAll(shell)));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith(prefix) && key !== cache)
    .map(key => caches.delete(key)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', event => {
  if (event.request.method !== 'GET' || !shell.includes(event.request.url)) return;
  event.respondWith(caches.open(cache).then(store => store.match(event.request))
    .then(hit => hit || fetch(event.request)));
});
