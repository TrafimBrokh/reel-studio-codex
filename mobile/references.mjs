import './reference-store.js';

export function setupReferences(add) {
  const $ = id => document.getElementById(id);
  const dialog = $('references');
  const library = globalThis.ReelReferences;
  const picker = $('referenceFile');
  const urls = [];
  let pairing = null;

  function clearList() {
    $('referenceList').replaceChildren();
    urls.splice(0).forEach(url => URL.revokeObjectURL(url));
  }
  function message(text) { $('referenceStatus').textContent = text; }
  function failure(error) {
    message(error.name === 'Error' ? error.message : 'Хранилище недоступно. Проверьте свободное место.');
  }
  function button(label, click) {
    const item = document.createElement('button');
    item.textContent = label;
    item.onclick = click;
    return item;
  }
  async function list() {
    const records = await library.list();
    clearList();
    if (!dialog.open) return;
    for (const {id, url, file} of records.reverse()) {
      const row = document.createElement('article');
      const name = document.createElement('strong');
      name.textContent = file?.name || 'Ссылка';
      row.append(name);
      if (url) {
        const link = document.createElement('input');
        link.readOnly = true;
        link.value = url;
        link.setAttribute('aria-label', 'Ссылка на референс');
        link.onclick = () => link.select();
        row.append(link);
      }
      if (file) {
        const player = document.createElement('video');
        player.controls = player.playsInline = true;
        player.preload = 'none';
        player.src = URL.createObjectURL(file);
        urls.push(player.src);
        const download = document.createElement('a');
        download.href = player.src;
        download.download = file.name;
        download.textContent = 'Скачать оригинал';
        row.append(player, download, button('Добавить в монтаж', async () => {
          dialog.close();
          document.body.inert = true;
          try { await add([file]); } finally { document.body.inert = false; }
        }));
      } else {
        row.append(button('Добавить свою копию видео', () => { pairing = url; picker.click(); }));
      }
      const remove = button('Удалить из референсов', async () => {
        if (!confirm('Удалить этот референс с устройства?')) return;
        try { await library.remove(id); await list(); } catch (error) { failure(error); }
      });
      remove.className = 'danger';
      row.append(remove);
      $('referenceList').append(row);
    }
  }
  async function save(files, url) {
    const form = new FormData();
    for (const file of files) form.append('videos', file);
    form.set('text', url);
    try {
      await library.save(form);
      $('referenceLink').value = '';
      message('Сохранено на устройстве.');
      await list();
    } catch (error) { failure(error); }
  }
  $('saveLink').onclick = () => save([], $('referenceLink').value);
  $('pickReference').onclick = () => { pairing = null; picker.click(); };
  picker.onchange = () => {
    const files = [...picker.files];
    picker.value = '';
    if (files.length) save(files, pairing || $('referenceLink').value);
  };
  $('closeReferences').onclick = () => dialog.close();
  dialog.onclose = clearList;
  function show(shared = false) {
    $('menu').close();
    dialog.showModal();
    message(shared ? 'Получено через «Поделиться».' : '');
    list().catch(failure);
  }
  $('openReferences').onclick = () => show();
  if (location.hash === '#references' || location.hash === '#reference-error') {
    const error = location.hash === '#reference-error';
    history.replaceState(null, '', location.pathname);
    show(!error);
    if (error) message('Не удалось принять референс. Вставьте ссылку или выберите короткое видео.');
  }
}
