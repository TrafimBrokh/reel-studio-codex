import {clip, empty, formats, fps, length, locate, project, reopen, split, startOf, total} from './model.mjs';

const $ = id => document.getElementById(id);
const $$ = selector => document.querySelectorAll(selector);
const video = $('video');
let edit = empty(), frame = 0, selected = 0, playing = false, currentPath, dirty = false;
let noticeTimer, animation, pendingSeek = null;
const assets = new Map(), undo = [];
const current = () => edit.cuts[selected];
const seconds = n => (n / fps).toFixed(2);
const clock = n => Math.floor(n / fps / 60) + ':' + String(Math.floor(n / fps) % 60).padStart(2, '0');

function notice(message) {
  clearTimeout(noticeTimer);
  $('notice').textContent = message;
  $('notice').hidden = false;
  noticeTimer = setTimeout(() => { $('notice').hidden = true; }, 4400);
}
function beforeEdit() {
  const snapshot = JSON.stringify({edit, frame});
  if (undo.at(-1) !== snapshot) undo.push(snapshot);
  if (undo.length > 40) undo.shift();
  $('undo').disabled = false;
  dirty = true;
}

function stop() {
  playing = false;
  cancelAnimationFrame(animation);
  video.pause();
  $('playIcon').setAttribute('d', 'M7 4L20 12 7 20Z');
  $('play').setAttribute('aria-label', 'Воспроизвести');
}
function tick() {
  if (!playing) return;
  const cut = current();
  const next = Math.floor(video.currentTime * fps);
  if (video.ended || next >= cut.end) {
    if (selected === edit.cuts.length - 1) {
      stop();
      seek(total(edit.cuts) - 1);
    } else {
      stop();
      select(selected + 1);
      play();
    }
    return;
  }
  if (!video.seeking && next >= cut.start) {
    frame = startOf(edit.cuts, selected) + next - cut.start;
    transport();
  }
  animation = requestAnimationFrame(tick);
}
function play() {
  if (playing) return stop();
  if (frame >= total(edit.cuts) - 1) seek(0);
  if (!assets.has(current().path)) return notice('Добавьте исходный файл ' + current().path);
  playing = true;
  $('playIcon').setAttribute('d', 'M5 4H10V20H5Z M14 4H19V20H14Z');
  $('play').setAttribute('aria-label', 'Пауза');
  video.play().catch(error => {
    if (error.name === 'AbortError') return;
    stop();
    notice('Нажмите ещё раз или проверьте формат видео.');
  });
  animation = requestAnimationFrame(tick);
}

function size() {
  const stage = $('canvas').parentElement;
  const [w, h] = formats[edit.format];
  const factor = Math.min(stage.clientWidth / w, stage.clientHeight / h);
  $('canvas').style.width = w * factor + 'px';
  $('canvas').style.height = h * factor + 'px';
}
new ResizeObserver(size).observe($('canvas').parentElement);
function overlay() {
  const cut = current();
  $('overlay').textContent = cut.text;
  $('overlay').style.top = cut.y * 100 + '%';
  $('overlay').style.color = cut.color;
  $('overlay').hidden = !assets.has(cut.path);
  video.style.objectFit = cut.fit;
  video.muted = cut.muted;
}
function transport() {
  $('time').textContent = clock(frame) + ' / ' + clock(total(edit.cuts));
  $('scrub').max = total(edit.cuts) - 1;
  $('scrub').value = frame;
  $('split').disabled = frame === startOf(edit.cuts, selected);
}
function applySeek() {
  if (pendingSeek !== null && video.readyState >= 1) {
    video.currentTime = pendingSeek;
    pendingSeek = null;
  }
}
video.addEventListener('loadedmetadata', applySeek);
video.addEventListener('error', () => {
  if (!video.hasAttribute('src')) return;
  stop();
  notice('Браузер не может декодировать видео. Попробуйте MP4 с H.264.');
});
function seek(to) {
  const pos = locate(edit.cuts, to);
  if (!pos) return;
  frame = Math.min(total(edit.cuts) - 1, Math.max(0, Math.round(to)));
  if (selected !== pos.index) {
    selected = pos.index;
    inspector();
    cards();
  }
  const path = current().path;
  const asset = assets.get(path);
  $('link').hidden = !!asset;
  $('play').disabled = !asset;
  if (currentPath !== asset?.url) {
    currentPath = asset?.url;
    if (asset) video.src = asset.url;
    else video.removeAttribute('src');
    video.load();
  }
  pendingSeek = asset ? pos.local / fps : null;
  applySeek();
  overlay();
  transport();
}

function inspector() {
  const cut = current();
  $('source').textContent = (selected + 1) + ' / ' + edit.cuts.length + '  ·  ' + cut.path;
  $('left').disabled = selected === 0;
  $('right').disabled = selected === edit.cuts.length - 1;
  $('caption').value = cut.text;
  $('position').value = cut.y;
  $('color').value = cut.color;
  $('start').max = cut.frames - 1;
  $('end').max = cut.frames;
  $('start').value = cut.start;
  $('end').value = cut.end;
  $('inTime').textContent = seconds(cut.start) + ' с';
  $('outTime').textContent = seconds(cut.end) + ' с';
  $('fit').textContent = cut.fit === 'contain' ? 'Заполнить' : 'Вписать';
  $('mute').textContent = cut.muted ? 'Вкл. звук' : 'Выкл. звук';
}
function cards() {
  const strip = $('clips');
  strip.replaceChildren();
  edit.cuts.forEach((cut, i) => {
    const button = document.createElement('button');
    button.setAttribute('aria-label', 'Клип ' + (i + 1) + ', ' + cut.path);
    button.setAttribute('aria-pressed', String(i === selected));
    const thumb = assets.get(cut.path)?.thumb;
    if (thumb) {
      const img = document.createElement('img');
      img.alt = '';
      img.src = thumb;
      button.append(img);
    }
    const label = document.createElement('span');
    label.textContent = seconds(length(cut)) + ' с';
    button.append(label);
    button.onclick = () => select(i);
    strip.append(button);
  });
  const button = strip.children[selected];
  if (button) {
    const a = button.getBoundingClientRect(), b = strip.getBoundingClientRect();
    if (a.x < b.x) strip.scrollLeft -= b.x - a.x;
    else if (a.right > b.right) strip.scrollLeft += a.right - b.right;
  }
}
function refresh(to = frame) {
  stop();
  const any = !!edit.cuts.length;
  $('welcome').hidden = any;
  $('edit').hidden = !any;
  $('undo').disabled = !undo.length;
  $('save').disabled = !any;
  $('name').value = edit.name;
  $('format').value = edit.format;
  if (!any) {
    video.removeAttribute('src');
    video.load();
    currentPath = undefined;
    return;
  }
  selected = locate(edit.cuts, to).index;
  size();
  cards();
  inspector();
  seek(to);
}
function select(index) { refresh(startOf(edit.cuts, index)); }

function loadAsset(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const probe = document.createElement('video');
    probe.muted = true;
    probe.playsInline = true;
    probe.preload = 'metadata';
    const timeout = setTimeout(fail, 15000);
    function fail() {
      clearTimeout(timeout);
      URL.revokeObjectURL(url);
      reject(Error('Не удалось открыть ' + file.name + '. Используйте короткое видео с поддерживаемым форматом.'));
    }
    probe.onerror = fail;
    probe.onloadedmetadata = () => {
      clearTimeout(timeout);
      if (!probe.videoWidth) return fail();
      let cut;
      try { cut = clip(file.name, probe.duration); } catch { return fail(); }
      probe.onerror = null;
      const asset = {file, url, cut};
      resolve(asset);
      // A thumbnail is optional. Playback uses the original file.
      probe.onloadeddata = () => {
        if (assets.get(file.name) !== asset) return;
        const canvas = document.createElement('canvas');
        canvas.width = 176;
        canvas.height = 114;
        const scale = Math.max(canvas.width / probe.videoWidth, canvas.height / probe.videoHeight);
        const w = probe.videoWidth * scale, h = probe.videoHeight * scale;
        canvas.getContext('2d').drawImage(probe, (176-w)/2, (114-h)/2, w, h);
        asset.thumb = canvas.toDataURL('image/jpeg', 0.8);
        cards();
      };
      probe.currentTime = Math.min(0.1, probe.duration / 2);
    };
    probe.src = url;
  });
}
async function add(files) {
  let first = edit.cuts.length;
  const missing = new Set(edit.cuts.filter(c => !assets.has(c.path)).map(c => c.path));
  let changed = false;
  const errors = [];
  for (const file of files) {
    if (assets.has(file.name) && edit.cuts.some(c => c.path === file.name)) {
      errors.push('Файл с именем ' + file.name + ' уже добавлен. Для повтора нажмите «Дублировать».');
      continue;
    }
    try {
      const asset = await loadAsset(file);
      if (missing.has(file.name)) {
        const original = edit.cuts.find(c => c.path === file.name);
        if (original.frames !== asset.cut.frames) {
          URL.revokeObjectURL(asset.url);
          throw Error('Длительность не совпадает. Выберите исходный ' + file.name);
        }
        missing.delete(file.name);
      } else {
        if (!changed && edit.cuts.length) beforeEdit();
        dirty = true;
        changed = true;
        edit.cuts.push({...asset.cut});
      }
      const old = assets.get(file.name);
      if (old) {
        URL.revokeObjectURL(old.url);
        undo.length = 0;
      }
      assets.set(file.name, asset);
    } catch (error) { errors.push(error.message); }
  }
  if (changed) select(first);
  else refresh();
  if (errors.length) notice(errors[0]);
  else if (missing.size) notice('Осталось выбрать файлов: ' + missing.size);
}
function replaceEdit(result) {
  stop();
  edit = result;
  dirty = false;
  undo.length = 0;
  assets.forEach(asset => URL.revokeObjectURL(asset.url));
  assets.clear();
  refresh(0);
}
function canReplace() {
  return !dirty || confirm('Выйти из проекта без сохранения изменений?');
}

for (const button of $$('[data-add]')) button.onclick = () => { stop(); $('media').click(); };
$('media').onchange = async () => {
  const files = Array.from($('media').files);
  $('media').value = '';
  if (files.length) {
    document.body.inert = true;
    try { await add(files); } finally { document.body.inert = false; }
  }
};
for (const button of $$('[data-open]')) button.onclick = () => { $('menu').close(); $('open').click(); };
$('open').onchange = async () => {
  const file = $('open').files[0];
  $('open').value = '';
  if (!file) return;
  try {
    if (file.size > 2 ** 22) throw Error('Слишком большой JSON.');
    const result = reopen(JSON.parse(await file.text()));
    if (canReplace()) {
      replaceEdit(result);
      notice('Выберите исходные видео с теми же именами.');
    }
  } catch (error) { notice(error.message); }
};
$('download').onclick = () => {
  stop();
  try {
    const data = JSON.stringify(project(edit), null, 2);
    const url = URL.createObjectURL(new Blob([data], {type:'application/json'}));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'reel-' + Date.now() + '.json';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    notice('Для рендера поместите JSON и исходники в одну папку на Mac.');
  } catch (error) { notice(error.message); }
};

$('options').onclick = () => { stop(); $('menu').showModal(); };
$('close').onclick = () => $('menu').close();
$('play').onclick = play;
$('scrub').oninput = e => { stop(); seek(+e.target.value); };
$('name').onchange = e => {
  beforeEdit();
  edit.name = e.target.value.trim() || 'Мой ролик';
  if (!edit.cuts.length) undo.length = 0;
  e.target.value = edit.name;
};
$('format').onchange = e => { beforeEdit(); edit.format = e.target.value; size(); };
$('reset').onclick = () => {
  if (canReplace()) { $('menu').close(); replaceEdit(empty()); }
};
for (const tab of $$('[data-panel]')) tab.onclick = () => {
  for (const sibling of $$('[data-panel]')) sibling.classList.toggle('active', tab === sibling);
  for (const panel of $$('.panel')) panel.hidden = panel.id !== tab.dataset.panel;
};
$('undo').onclick = () => {
  if (!undo.length) return;
  const old = JSON.parse(undo.pop());
  edit = old.edit;
  dirty = true;
  refresh(old.frame);
};
$('split').onclick = () => {
  beforeEdit();
  if (split(edit.cuts, frame)) refresh();
};
$('mute').onclick = () => { beforeEdit(); current().muted = !current().muted; refresh(); };
$('fit').onclick = () => { beforeEdit(); current().fit = current().fit === 'cover' ? 'contain' : 'cover'; refresh(); };
function move(delta) {
  beforeEdit();
  const to = selected + delta;
  const [cut] = edit.cuts.splice(selected, 1);
  edit.cuts.splice(to, 0, cut);
  select(to);
}
$('left').onclick = () => move(-1);
$('right').onclick = () => move(1);
$('copy').onclick = () => {
  beforeEdit();
  edit.cuts.splice(selected + 1, 0, {...current()});
  select(selected + 1);
};
$('remove').onclick = () => {
  if (edit.cuts.length === 1) return notice('В меню выберите «Новый монтаж», чтобы начать заново.');
  beforeEdit();
  edit.cuts.splice(selected, 1);
  select(Math.min(selected, edit.cuts.length - 1));
};
function gesture(id, callback) {
  let editing = false;
  $(id).oninput = event => {
    stop();
    if (!editing) beforeEdit();
    editing = true;
    callback(event.target.value);
  };
  $(id).onchange = $(id).onblur = () => { editing = false; };
}
for (const field of ['start','end']) gesture(field, value => {
  const cut = current();
  if (field === 'start') cut.start = Math.min(+value, cut.end - 1);
  else cut.end = Math.max(+value, cut.start + 1);
  const local = field === 'start' ? 0 : length(cut) - 1;
  inspector();
  $('clips').children[selected].querySelector('span').textContent = seconds(length(cut)) + ' с';
  seek(startOf(edit.cuts, selected) + local);
});
gesture('caption', value => { current().text = value; overlay(); });
gesture('color', value => { current().color = value; overlay(); });
gesture('position', value => { current().y = +value; overlay(); });

// Only an explicit save writes files to persistent browser storage.
const db = new Promise((resolve, reject) => {
  const req = indexedDB.open('reel-studio-mobile', 1);
  req.onupgradeneeded = () => req.result.createObjectStore('drafts');
  req.onsuccess = () => resolve(req.result);
  req.onerror = () => reject(req.error);
});
async function draft(method, value) {
  const connection = await db;
  return new Promise((resolve, reject) => {
    const tx = connection.transaction('drafts', ['put','delete'].includes(method) ? 'readwrite' : 'readonly');
    const store = tx.objectStore('drafts');
    const request = method === 'put' ? store.put(value, 'current') : store[method]('current');
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = () => reject(tx.error);
  });
}
function saved(exists) {
  for (const button of $$('[data-restore], #discard')) button.hidden = !exists;
}
draft('count').then(saved).catch(() => { $('save').hidden = true; });
$('save').onclick = async () => {
  if (!$('discard').hidden && !confirm('Заменить сохранённый черновик?')) return;
  $('menu').close();
  document.body.inert = true;
  try {
    const files = [...new Set(edit.cuts.map(c => c.path))].map(path => assets.get(path)?.file);
    if (files.includes(undefined)) return notice('Сначала добавьте исходные видео.');
    await draft('put', {data: project(edit), files});
    saved(true);
    dirty = false;
    notice('Черновик сохранён на устройстве.');
  } catch { notice('Не удалось сохранить черновик. Проверьте свободное место и скачайте JSON.'); }
  finally { document.body.inert = false; }
};
$('discard').onclick = async () => {
  if (!confirm('Удалить сохранённый черновик с этого устройства?')) return;
  try { await draft('delete'); saved(false); }
  catch { notice('Не удалось удалить черновик.'); }
  $('menu').close();
};
for (const button of $$('[data-restore]')) button.onclick = async () => {
  if (!canReplace()) return;
  $('menu').close();
  document.body.inert = true;
  try {
    const {data, files} = await draft('get');
    replaceEdit(reopen(data));
    await add(files);
  } catch { notice('Черновик недоступен.'); }
  finally { document.body.inert = false; }
};
refresh();
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').catch(() =>
    notice('Офлайн-режим недоступен. Откройте приложение по HTTPS или на localhost.'));
}
