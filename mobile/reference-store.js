// Used by both the classic service worker and the reference picker.
globalThis.ReelReferences = (() => {
  function link(text) {
    const raw = String(text).match(/https:\/\/[^\s<>"']+/i)?.[0].replace(/[.,!?)\]]+$/, '');
    if (!raw || raw.length > 4096) return '';
    try {
      const url = new URL(raw);
      return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
    } catch { return ''; }
  }

  function records(form) {
    const files = form.getAll('videos');
    const url = link(form.get('url')) || link(form.get('text')) || link(form.get('title'));
    if (!files.length && !url) throw Error('Вставьте ссылку HTTPS или выберите видео.');
    if (files.length > 5 || files.reduce((n, file) => n + file.size, 0) > 512 * 1024 ** 2)
      throw Error('Выберите до пяти видео общим размером до 512 МБ.');
    return (files.length ? files : [null]).map(file => {
      if (files.length && (!(file instanceof File) || !file.size ||
          /[\\/\x00-\x1f]/.test(file.name) || !/\.(mp4|mov|webm|m4v|mkv|avi|mpg|mpeg|mts|m2ts)$/i.test(file.name)))
        throw Error('Нужен видеофайл, например MP4 или MOV.');
      return {url, file};
    });
  }

  function access(write) {
    return new Promise((resolve, reject) => {
      const open = indexedDB.open('reel-studio-references', 1);
      open.onupgradeneeded = () => open.result.createObjectStore('items', {keyPath:'id', autoIncrement:true});
      open.onerror = () => reject(open.error);
      open.onsuccess = () => {
        const db = open.result;
        const tx = db.transaction('items', write ? 'readwrite' : 'readonly');
        db.close();
        const store = tx.objectStore('items');
        const result = write ? write(store) : store.getAll();
        tx.oncomplete = () => resolve(result?.result);
        tx.onabort = () => reject(tx.error);
      };
    });
  }
  function save(form) {
    const items = records(form);
    return access(store => items.forEach(item => store.add(item)));
  }
  return {records, save, list: () => access(), remove: id => access(store => store.delete(id))};
})();
