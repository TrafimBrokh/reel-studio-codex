import {paths, project, reopen} from './model.mjs';

export function draftRecord(edit, assets) {
  const files = paths(edit).map(path => assets.get(path)?.file);
  if (files.includes(undefined)) throw Error('Сначала добавьте исходные файлы.');
  return {data: project(edit), files, updated: Date.now()};
}

// Reuse only explicitly selected originals. The player also probes the actual duration.
export function resolveFiles(edit, assets, record) {
  const durations = source => new Map([...source.cuts, ...(source.bed ? [source.bed] : [])]
    .map(cut => [cut.path, cut.frames]));
  const needed = durations(edit), saved = durations(reopen(record.data));
  return record.files.filter(file => !assets.has(file.name) && needed.has(file.name) &&
    needed.get(file.name) === saved.get(file.name));
}

let connection;
function database() {
  if (!connection) connection = new Promise((resolve, reject) => {
    // Keep the original database and read its "current" key alongside newer drafts.
    const request = indexedDB.open('reel-studio-mobile', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('drafts');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  return connection;
}
export async function drafts(method, key, value) {
  const db = await database();
  return new Promise((resolve, reject) => {
    const tx = db.transaction('drafts', ['put','delete'].includes(method) ? 'readwrite' : 'readonly');
    const store = tx.objectStore('drafts');
    tx.onabort = () => reject(tx.error);
    if (method === 'list') {
      const rows = [];
      const request = store.openCursor();
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) return;
        const {data, updated, files} = cursor.value;
        rows.push({key:cursor.key, name:data.name, count:files.length, updated:updated || 0});
        cursor.continue();
      };
      tx.oncomplete = () => resolve(rows.sort((a,b) => b.updated - a.updated));
    } else {
      const request = method === 'put' ? store.put(value, key) : store[method](key);
      tx.oncomplete = () => resolve(request.result);
    }
  });
}
