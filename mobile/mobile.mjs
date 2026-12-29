import {setupAssist} from './assist.mjs';
import {setupHandoff} from './handoff.mjs';
import {captionsFor, parseSrt} from './cues.mjs';
import {setupVoice} from './voice.mjs';
import {draftRecord, drafts, resolveFiles} from './drafts.mjs';
import {setupReferences} from './references.mjs';
import {captionAt, clip, empty, formats, fps, length, level, locate, paths, project, reopen, soundtrack, split, startOf, total} from './model.mjs';
import {writeCaption, previewStyle, mixer, opacity, outputSize, recordMovie, title} from './movie.mjs';

const $ = id => document.getElementById(id);
const $$ = selector => document.querySelectorAll(selector);
const video = $('video');
const background = $('background');
let context, monitor;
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
  background.pause();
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
      play(true);
    }
    return;
  }
  if (!video.seeking && next >= cut.start) {
    frame = startOf(edit.cuts, selected) + next - cut.start;
    pulse();
    transport();
  }
  animation = requestAnimationFrame(tick);
}
function play(continuing = false) {
  if (playing) return stop();
  if (!continuing && frame >= total(edit.cuts) - 1) seek(0);
  if (!assets.has(current().path)) return notice('Добавьте исходный файл ' + current().path);
  if (edit.bed && !assets.has(edit.bed.path)) return notice('Выберите ' + edit.bed.path + ' во вкладке «Звук».');
  const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
  if (!monitor && Context) {
    try {
      context = new Context();
      monitor = mixer(context, video, background, context.destination);
      video.volume = background.volume = 1;
    } catch { return notice('Не удалось подключить звук. Попробуйте перезапустить браузер.'); }
  }
  pulse();
  playing = true;
  $('playIcon').setAttribute('d', 'M5 4H10V20H5Z M14 4H19V20H14Z');
  $('play').setAttribute('aria-label', 'Пауза');
  const bed = edit.bed;
  const useBed = bed && bed.volume && frame + bed.start < bed.frames;
  if (useBed) background.currentTime = (frame + bed.start) / fps;
  Promise.all([context?.resume(), video.play(), useBed && background.play()]).catch(error => {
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
  previewStyle(video, current());
}
new ResizeObserver(size).observe($('canvas').parentElement);
let activeCue;
function overlay() {
  const cut = current();
  const layer = $('overlay');
  [layer.width, layer.height] = outputSize(edit.format, 720);
  title(layer.getContext('2d'), cut);
  $('subtitles').width = layer.width;
  $('subtitles').height = layer.height;
  activeCue = null;
  layer.hidden = !assets.has(cut.path);
  video.style.objectFit = cut.fit;
  previewStyle(video, cut);
  pulse();
}
function pulse() {
  const cut = current();
  const elapsed = (frame - startOf(edit.cuts, selected)) / fps;
  const cue = captionAt(edit, frame);
  if (cue !== activeCue) {
    activeCue = cue;
    const layer = $('subtitles'), ctx = layer.getContext('2d');
    ctx.clearRect(0,0,layer.width,layer.height);
    writeCaption(ctx,cue);
    layer.hidden = !assets.has(cut.path);
  }
  const alpha = opacity(cut, elapsed);
  video.style.opacity = $('overlay').style.opacity = alpha;
  video.muted = !level(cut);
  if (monitor) monitor(cut, elapsed, edit.bed);
  else {
    video.volume = level(cut) * alpha;
    background.volume = edit.bed?.volume ?? 0;
  }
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
video.addEventListener('resize', () => previewStyle(video, current()));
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
  $('mask').value = cut.mask || '';
  $('effect').value = cut.effect || '';
  $('position').value = cut.y;
  $('fontSize').value = cut.fontSize;
  $('color').value = cut.color;
  $('start').max = cut.frames - 1;
  $('end').max = cut.frames;
  $('start').value = cut.start;
  $('end').value = cut.end;
  $('inTime').textContent = seconds(cut.start) + ' с';
  $('outTime').textContent = seconds(cut.end) + ' с';
  $('fit').textContent = cut.fit === 'contain' ? 'Заполнить' : 'Вписать';
  $('mute').textContent = cut.muted ? 'Вкл. звук' : 'Выкл. звук';
  $('fade').setAttribute('aria-pressed', String(cut.fade));
  $('fade').textContent = (cut.fade ? '✓ ' : '') + 'Затемнение по краям клипа';
  $('volume').value = Math.round(level(cut) * 100);
  $('voiceLevel').textContent = $('volume').value + '%';
  const bed = edit.bed, asset = bed && assets.get(bed.path);
  $('saveBed').hidden = !asset;
  if (asset) {
    $('saveBed').href = asset.url;
    $('saveBed').download = bed.path;
  } else $('saveBed').removeAttribute('href');
  $('bedDetails').hidden = $('dropSound').hidden = !bed;
  $('pickSound').textContent = bed ? (asset ? '♫ ' : 'Выбрать ') + bed.path : 'Добавить аудио';
  if (asset && asset.url !== background.src) background.src = asset.url;
  else if (!asset && background.hasAttribute('src')) {
    background.removeAttribute('src');
    background.load();
  }
  if (bed) {
    $('gain').value = Math.round(bed.volume * 100);
    $('bedLevel').textContent = $('gain').value + '%';
    $('offset').max = bed.frames - 1;
    $('offset').value = bed.start;
    $('bedTime').textContent = seconds(bed.start) + ' с';
  }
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
  $('saveBundle').disabled = $('download').disabled = $('save').disabled = !any;
  $('name').value = edit.name;
  $('format').value = edit.format;
  if (!any) {
    background.removeAttribute('src');
    background.load();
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

function loadAsset(file, sound = false) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const probe = document.createElement(sound ? 'audio' : 'video');
    probe.muted = true;
    probe.playsInline = true;
    probe.preload = 'metadata';
    const timeout = setTimeout(fail, 15000);
    function fail() {
      clearTimeout(timeout);
      URL.revokeObjectURL(url);
      reject(Error('Не удалось открыть ' + file.name + '. Проверьте формат и длительность файла.'));
    }
    probe.onerror = fail;
    probe.onloadedmetadata = () => {
      clearTimeout(timeout);
      if (!sound && !probe.videoWidth) return fail();
      let cut;
      try { cut = (sound ? soundtrack : clip)(file.name, probe.duration); } catch { return fail(); }
      probe.onerror = null;
      const asset = {file, url, cut};
      resolve(asset);
      if (sound) return;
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
async function add(files, sound = false, voice = false) {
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
      const relinkBed = edit.bed?.path === file.name;
      const asset = await loadAsset(file, sound || relinkBed);
      if (relinkBed || missing.has(file.name)) {
        const original = relinkBed ? edit.bed : edit.cuts.find(c => c.path === file.name);
        if (original.frames !== asset.cut.frames) {
          URL.revokeObjectURL(asset.url);
          throw Error('Длительность не совпадает. Выберите исходный ' + file.name);
        }
        missing.delete(file.name);
      } else if (sound) {
        beforeEdit();
        edit.bed = {...asset.cut};
        if (voice) edit.bed.volume = 1;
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
  draftKey = undefined;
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
for (const button of $$('[data-camera]')) button.onclick = () => { stop(); $('menu').close(); $('camera').click(); };
$('pickSound').onclick = () => { stop(); $('sound').click(); };
$('dropSound').onclick = () => { beforeEdit(); delete edit.bed; refresh(); };
for (const id of ['media','camera','sound']) $(id).onchange = async () => {
  const files = Array.from($(id).files);
  $(id).value = '';
  if (files.length) {
    document.body.inert = true;
    try { await add(files, id === 'sound'); } finally { document.body.inert = false; }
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
      notice('Выберите исходные видео с теми же именами.' + (edit.bed ? ' Аудио добавьте во вкладке «Звук».' : ''));
    }
  } catch (error) { notice(error.message); }
};
$('download').onclick = () => {
  stop();
  $('menu').close();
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

function sources(select) {
  select.replaceChildren();
  edit.cuts.forEach((cut, i) => select.add(new Option('Клип ' + (i+1) + ' · ' + cut.path, 'v'+i)));
  if (edit.bed) select.add(new Option('Фон · ' + edit.bed.path, 'a0'));
  select.value = 'v' + selected;
}
function applyCaptions(source, segments) {
  const cues = captionsFor(edit, source, segments);
  if (edit.captions?.length && !confirm(source === 'a0' ?
      'Заменить все субтитры?' : 'Заменить субтитры выбранного клипа?')) return false;
  beforeEdit();
  edit.captions = cues;
  refresh();
  return true;
}
function showCues() {
  stop();
  sources($('cueSource'));
  const list = $('cueList');
  list.replaceChildren();
  $('clearCues').hidden = !edit.captions?.length;
  (edit.captions || []).forEach((cue, i) => {
    const button = document.createElement('button');
    button.textContent = seconds(cue.from) + ' с · ' + cue.text;
    button.onclick = () => {
      const text = prompt('Исправьте текст или очистите, чтобы удалить', cue.text);
      if (text === null) return;
      if (text.length > 1000) return alert('Максимум 1000 символов.');
      beforeEdit();
      if (text.trim()) cue.text = text.trim();
      else edit.captions.splice(i,1);
      refresh(cue.from);
      showCues();
    };
    list.append(button);
  });
  if (!$('cueDialog').open) $('cueDialog').showModal();
}
$('openCaptions').onclick = showCues;
$('closeCues').onclick = () => $('cueDialog').close();
$('clearCues').onclick = () => {
  beforeEdit();
  delete edit.captions;
  $('cueDialog').close();
  refresh();
};
$('loadSrt').onclick = () => $('srt').click();
$('srt').onchange = async () => {
  const file = $('srt').files[0];
  $('srt').value = '';
  if (!file) return;
  const source = $('cueSource').value;
  try {
    if (file.size > 2 ** 22) throw Error('Слишком большой SRT.');
    if (applyCaptions(source, parseSrt(await file.text()))) showCues();
  } catch (error) { alert(error.message); }
};

const output = $('output');
let recording, movie;
function freshPlayer(id) {
  // A media element can only be bound to one MediaElementAudioSourceNode.
  const previous = $(id);
  const player = previous.cloneNode(false);
  previous.replaceWith(player);
  return player;
}
function exportInfo() {
  const [w, h] = outputSize(edit.format, +$('resolution').value);
  $('outStatus').textContent = w + ' × ' + h + ' · ' + seconds(total(edit.cuts)) + ' с · MP4 или WebM';
}
$('resolution').onchange = exportInfo;
$('export').onclick = () => {
  stop();
  $('quality').hidden = $('startExport').hidden = false;
  $('saveMovie').hidden = $('share').hidden = $('result').hidden = true;
  exportInfo();
  output.showModal();
};
$('startExport').onclick = async () => {
  if (recording) return;
  const controller = new AbortController();
  recording = controller;
  $('quality').hidden = $('startExport').hidden = true;
  $('recording').hidden = false;
  $('progress').value = 0;
  $('dismiss').textContent = 'Отменить';
  $('outStatus').textContent = 'Подготовка видео…';
  try {
    movie = await recordMovie(edit, assets, {
      canvas: $('movie'), video: freshPlayer('sourceVideo'), audio: freshPlayer('sourceAudio'),
      resolution: +$('resolution').value, signal: controller.signal,
      progress: fraction => {
        $('progress').value = fraction;
        const status = 'Запись · ' + Math.floor(100 * fraction) + '%';
        if ($('outStatus').textContent !== status) $('outStatus').textContent = status;
      }
    });
    const link = $('saveMovie');
    $('result').src = link.href = URL.createObjectURL(movie);
    link.download = movie.name;
    $('result').hidden = link.hidden = false;
    $('outStatus').textContent = movie.name + ' · ' + (movie.size / 1048576).toFixed(1) + ' МБ';
    if (navigator.share && navigator.canShare?.({files: [movie]})) $('share').hidden = false;
  } catch (error) {
    $('quality').hidden = $('startExport').hidden = false;
    $('outStatus').textContent = controller.signal.aborted ? 'Экспорт остановлен.' :
      (error.name === 'Error' ? error.message : 'Запись не удалась. Проверьте формат исходников и попробуйте 720p.');
  } finally {
    recording = null;
    $('recording').hidden = true;
    $('dismiss').textContent = 'Закрыть';
  }
};
$('share').onclick = async () => {
  try { await navigator.share({files: [movie]}); }
  catch (error) {
    if (error.name !== 'AbortError') $('outStatus').textContent = 'Не удалось поделиться. Скачайте видео на устройство.';
  }
};
$('dismiss').onclick = () => { if (recording) recording.abort(); else output.close(); };
output.oncancel = event => {
  if (recording) { event.preventDefault(); recording.abort(); }
};
document.addEventListener('visibilitychange', () => { if (document.hidden) recording?.abort(); });
output.onclose = () => {
  if (movie) {
    $('result').pause();
    $('result').removeAttribute('src');
    $('result').load();
    URL.revokeObjectURL($('saveMovie').href);
    $('saveMovie').removeAttribute('href');
    movie = null;
  }
};

$('options').onclick = () => {
  stop();
  $('saveCopy').hidden = !draftKey;
  $('save').textContent = draftKey ? 'Обновить черновик' : 'Сохранить черновик';
  drafts('count').then(saved).catch(() => saved(false));
  $('menu').showModal();
};
$('close').onclick = () => $('menu').close();
$('play').onclick = () => play();
$('scrub').oninput = e => { stop(); seek(+e.target.value); };
$('name').onchange = e => {
  beforeEdit();
  edit.name = e.target.value.trim() || 'Мой ролик';
  if (!edit.cuts.length) undo.length = 0;
  e.target.value = edit.name;
};
$('format').onchange = e => { beforeEdit(); edit.format = e.target.value; size(); overlay(); };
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
$('fade').onclick = () => { beforeEdit(); current().fade = !current().fade; refresh(); };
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
for (const field of ['mask','effect']) $(field).onchange = e => {
  stop();
  beforeEdit();
  if (e.target.value) current()[field] = e.target.value;
  else delete current()[field];
  overlay();
};
gesture('caption', value => { current().text = value; overlay(); });
gesture('color', value => { current().color = value; overlay(); });
gesture('position', value => { current().y = +value; overlay(); });
gesture('fontSize', value => { current().fontSize = +value; overlay(); });
gesture('volume', value => {
  current().muted = +value === 0;
  if (+value) current().volume = +value / 100;
  inspector();
  pulse();
});
gesture('gain', value => { edit.bed.volume = +value / 100; inspector(); pulse(); });
gesture('offset', value => { edit.bed.start = +value; inspector(); });

// Saving an open draft and saving a new copy are separate actions.
let draftKey;
function saved(exists) {
  for (const button of $$('[data-restore]')) button.hidden = !exists;
}
drafts('count').then(saved).catch(() => { $('save').hidden = true; });
async function saveDraft(copy) {
  if (draftKey && !copy && !confirm('Обновить этот черновик на устройстве?')) return;
  $('menu').close();
  document.body.inert = true;
  try {
    const record = draftRecord(edit, assets);
    const key = draftKey && !copy ? draftKey : crypto.randomUUID();
    await drafts('put', key, record);
    draftKey = key;
    saved(true);
    dirty = false;
    notice('Черновик сохранён на устройстве.');
  } catch (error) {
    notice(error.name === 'Error' ? error.message : 'Не удалось сохранить черновик. Проверьте свободное место и скачайте JSON.');
  } finally { document.body.inert = false; }
}
$('save').onclick = () => saveDraft(false);
$('saveCopy').onclick = () => saveDraft(true);

async function restoreDraft(key, resolveOnly) {
  if (!resolveOnly && !canReplace()) return;
  $('drafts').close();
  document.body.inert = true;
  try {
    const record = await drafts('get', key);
    if (resolveOnly) {
      const matches = resolveFiles(edit, assets, record);
      if (!matches.length) return notice('Нет совпадений по именам и длительности.');
      if (!confirm('Подставить файлы из этого черновика? Проверьте содержимое.\n' +
          matches.map(file => file.name).join('\n'))) return;
      await add(matches);
    } else {
      const restored = reopen(record.data);
      const files = resolveFiles(restored, new Map(), record);
      replaceEdit(restored);
      draftKey = key;
      await add(files);
    }
  } catch { notice('Черновик недоступен.'); }
  finally { document.body.inert = false; }
}

async function listDrafts() {
  const list = $('draftList');
  list.replaceChildren();
  const rows = await drafts('list');
  saved(rows.length);
  if (!rows.length) { $('drafts').close(); return; }
  const missing = paths(edit).some(path => !assets.has(path));
  for (const {key, name, count, updated} of rows) {
    const row = document.createElement('article');
    const open = document.createElement('button');
    open.textContent = (key === draftKey ? '✓ ' : '') + name;
    open.onclick = () => restoreDraft(key, false);
    const info = document.createElement('p');
    info.textContent = 'Файлов ' + count + (updated ? ' · ' + new Date(updated).toLocaleString('ru') : '');
    row.append(open, info);
    if (missing) {
      const resolve = document.createElement('button');
      resolve.textContent = 'Взять недостающие исходники';
      resolve.onclick = () => restoreDraft(key, true);
      row.append(resolve);
    }
    const remove = document.createElement('button');
    remove.className = 'danger';
    remove.textContent = 'Удалить';
    remove.onclick = async () => {
      if (!confirm('Удалить «' + name + '» с этого устройства?')) return;
      try {
        await drafts('delete', key);
        if (key === draftKey) { draftKey = undefined; dirty = true; }
        await listDrafts();
      } catch { $('drafts').close(); notice('Не удалось удалить черновик.'); }
    };
    row.append(remove);
    list.append(row);
  }
  $('drafts').showModal();
}
$('closeDrafts').onclick = () => $('drafts').close();
for (const button of $$('[data-restore]')) button.onclick = () => {
  $('menu').close();
  listDrafts().catch(() => notice('Хранилище недоступно.'));
};
refresh();
setupReferences(add);
setupAssist({getEdit:()=>edit, assets, stop, sources, applyCaptions, notice});
setupHandoff({getEdit:()=>edit, assets, canReplace, replaceEdit, add, stop, notice});
setupVoice(stop, add, () => edit.bed, notice);
if ('serviceWorker' in navigator) {
  navigator.serviceWorker.register('./sw.js').catch(() =>
    notice('Офлайн-режим недоступен. Откройте приложение по HTTPS или на localhost.'));
}
