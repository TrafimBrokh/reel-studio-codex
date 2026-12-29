import {paths, project} from './model.mjs';

const endpoint = '/api/mobile/jobs';
const historyKey = 'reel-studio-mobile-jobs-v1';
const validId = id => typeof id === 'string' && /^[a-zA-Z0-9_-]{1,128}$/.test(id);

function sourceFile(edit, assets, source) {
  const track = source === 'a0' ? edit.bed : /^v\d+$/.test(source) && edit.cuts[+source.slice(1)];
  const file = assets.get(track?.path)?.file;
  if (!file) throw Error('Выберите исходный файл дорожки.');
  return file;
}
export function submission(edit, assets, operation, source) {
  if (!['render','captions'].includes(operation)) throw Error('Неизвестная операция.');
  const form = new FormData();
  form.set('operation',operation);
  form.set('project',JSON.stringify(project(edit)));
  const job = {operation};
  if (operation === 'captions') {
    const file = sourceFile(edit, assets, source);
    Object.assign(job, {source, name:file.name, size:file.size});
    form.set('source',source);
    form.append('files',file);
  } else {
    for (const path of paths(edit)) {
      const file = assets.get(path)?.file;
      if (!file || file.name !== path) throw Error('Добавьте исходный файл ' + path);
      form.append('files',file);
    }
  }
  return {form,job};
}
export function checkSource(edit, assets, job) {
  const file = sourceFile(edit, assets, job.source);
  if (file.name !== job.name || file.size !== job.size)
    throw Error('Откройте исходный проект и проверьте порядок клипов.');
}
function checkKey(key) {
  if (!key || !/^[!-~]+$/.test(key)) throw Error('Введите ключ своего сервера.');
  return 'Bearer ' + key;
}
function httpError(status) {
  if (status === 401 || status === 403) return Error('Проверьте ключ сервера.');
  if (status === 413) return Error('Проект превышает лимит сервера.');
  if (status === 404) return Error('Сервер или задание не найдено.');
  return Error('Сервер не принял запрос (' + status + ').');
}
export function upload(form, key, progress) {
  return new Promise((resolve,reject) => {
    const auth = checkKey(key);
    const xhr = new XMLHttpRequest();
    xhr.open('POST',endpoint);
    xhr.setRequestHeader('Authorization',auth);
    xhr.responseType = 'json';
    xhr.timeout = 900000;
    xhr.upload.onprogress = e => { if (e.lengthComputable) progress(e.loaded/e.total); };
    xhr.onerror = xhr.onabort = xhr.ontimeout = () => reject(Error('Не удалось передать файлы. Проверьте соединение.'));
    xhr.onload = () => {
      if (xhr.status < 200 || xhr.status >= 300) return reject(httpError(xhr.status));
      if (!validId(xhr.response?.id)) return reject(Error('Сервер не вернул номер задания.'));
      resolve(xhr.response.id);
    };
    xhr.send(form);
  });
}
export async function readJob(id, key, result = false) {
  if (!validId(id)) throw Error('Проверьте номер задания.');
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), result ? 900000 : 15000);
  try {
    const response = await fetch(endpoint + '/' + id + (result ? '/result' : ''), {
      headers:{Authorization:checkKey(key)}, cache:'no-store', redirect:'error', signal:controller.signal
    });
    if (!response.ok) throw httpError(response.status);
    if (result && response.headers.get('Content-Type')?.startsWith('video/mp4')) return await response.blob();
    const data = await response.json();
    if (!result && !['queued','running','done','failed'].includes(data.state))
      throw Error('Неизвестное состояние задания.');
    return data;
  } finally { clearTimeout(timeout); }
}

// Re-check immediately on return. A sleeping phone can suspend page timers.
// Retry reads after a dropped connection but never replay the media POST.
export function monitorJob(read, status, finish, delay = 3500) {
  let timer, closed = false, busy = false;
  function stop() { clearTimeout(timer); closed = true; }
  async function check() {
    if (busy || closed) return;
    clearTimeout(timer);
    busy = true;
    try {
      const data = await read();
      if (closed) return;
      if (data.state === 'done' || data.state === 'failed') {
        stop();
        finish(data);
      } else status(data);
    } catch (error) {
      if (closed) return;
      const retry = error.name === 'TypeError' || error.name === 'AbortError';
      if (!retry) stop();
      status({error:retry ? 'Нет связи. Повторяю проверку…' : error.message});
    } finally {
      busy = false;
      if (!closed) timer = setTimeout(check, delay);
    }
  }
  check();
  return {stop,check};
}

export function setupAssist({getEdit, assets, stop, sources, applyCaptions, notice}) {
  const $ = id => document.getElementById(id);
  const dialog = $('assist'), progress = $('jobProgress'), status = $('jobStatus');
  const history = $('jobList'), token = $('jobKey');
  const statusText = text => { status.textContent = text; };
  const errorText = error => statusText(error.name === 'Error' ? error.message : 'Проверьте соединение и формат ответа.');
  let jobs = [], poll, active, movie, busy = false, notify = false;
  try {
    const saved = JSON.parse(localStorage.getItem(historyKey));
    if (Array.isArray(saved)) jobs = saved.filter(j => validId(j?.id) && ['render','captions'].includes(j.operation));
  } catch { /* The session remains usable without persistent storage. */ }
  function showHistory() {
    history.replaceChildren();
    for (const job of jobs) {
      const name = job.operation === 'render' ? 'Видео' : 'Субтитры';
      history.add(new Option(name + ' · ' + job.id, job.id));
    }
    $('jobHistory').hidden = !jobs.length;
  }
  function persist() {
    showHistory();
    try { localStorage.setItem(historyKey,JSON.stringify(jobs)); }
    catch { statusText('История доступна только до закрытия страницы.'); }
  }
  function lock(value) {
    busy = value;
    for (const field of dialog.querySelectorAll('button,input,select')) field.disabled = value;
  }
  function reset() {
    poll?.stop();
    poll = active = undefined;
    $('jobBadge').hidden = $('fetchResult').hidden = $('downloadResult').hidden = true;
    progress.value = 0;
    statusText('');
    if (movie) URL.revokeObjectURL(movie);
    movie = null;
  }
  function complete(data) {
    const success = data.state === 'done';
    const text = success ? 'Результат готов' : 'Задание не выполнено';
    $('jobBadge').textContent = success ? 'Готово' : 'Ошибка';
    if (success) {
      progress.value = 100;
      $('fetchResult').textContent = active.operation === 'render' ? 'Получить видео' : 'Применить субтитры';
      $('fetchResult').hidden = false;
    }
    statusText(text + (data.error ? ' · ' + String(data.error).slice(0,250) : ''));
    if (!dialog.open) notice(text);
    if (notify && navigator.serviceWorker) {
      navigator.serviceWorker.ready.then(reg => reg.showNotification('Reel Studio',
        {body:text, icon:'./icon-192.png'})).catch(() => {});
    }
  }
  function track(job) {
    const key = token.value.trim();
    checkKey(key);
    reset();
    active = job;
    $('jobBadge').hidden = false;
    $('jobBadge').textContent = 'Проверка';
    statusText('Запрашиваю состояние…');
    poll = monitorJob(() => readJob(job.id, key), data => {
      if (data.error) { statusText(data.error); $('jobBadge').textContent = 'Сервер'; return; }
      progress.value = Math.max(0, Math.min(100, Number(data.progress) || 0));
      $('jobBadge').textContent = Math.floor(progress.value) + '%';
      statusText((data.state === 'queued' ? 'В очереди' : 'В работе') + ' · ' + $('jobBadge').textContent);
    }, complete);
  }
  function show(mode) {
    if (!isSecureContext) {
      $('menu').close();
      $('cueDialog').close();
      return notice('Для подключения откройте приложение по HTTPS или на localhost.');
    }
    stop();
    $('menu').close();
    $('cueDialog').close();
    const any = !!getEdit().cuts.length;
    $('jobSetup').hidden = !any;
    if (any) {
      sources($('jobSource'));
      if (mode === 'captions') $('jobSource').value = $('cueSource').value;
      if (mode) $('jobMode').value = mode;
      $('jobMode').onchange();
    }
    $('jobHost').textContent = location.origin;
    dialog.showModal();
  }
  showHistory();
  $('jobMode').onchange = () => { $('jobSource').hidden = $('jobMode').value !== 'captions'; };
  $('openAssist').onclick = $('jobBadge').onclick = () => show();
  $('autoCaptions').onclick = () => show('captions');
  $('serverExport').onclick = () => { $('output').close(); show('render'); };
  $('closeAssist').onclick = () => dialog.close();
  dialog.oncancel = event => { if (busy) event.preventDefault(); };
  $('jobSend').onclick = async () => {
    try {
      const key = token.value.trim();
      checkKey(key);
      const {form,job} = submission(getEdit(), assets, $('jobMode').value, $('jobSource').value);
      const files = form.getAll('files');
      const size = files.reduce((n,f) => n + f.size,0);
      if (!confirm('Отправить JSON проекта и исходники на ' + location.origin + '?\n' +
          files.map(f => f.name).join('\n') + '\n' + (size/1048576).toFixed(1) + ' МБ')) return;
      reset();
      lock(true);
      statusText('Передача файлов…');
      job.id = await upload(form,key, fraction => {
        progress.value = Math.round(fraction*100);
        statusText('Передача файлов · ' + progress.value + '%');
      });
      jobs.unshift(job);
      persist();
      track(job);
    } catch (error) { errorText(error); }
    finally { lock(false); }
  };
  $('resumeJob').onclick = () => {
    try { track(jobs[history.selectedIndex]); } catch (error) { errorText(error); }
  };
  history.onchange = reset;
  token.oninput = reset;
  $('forgetJob').onclick = () => {
    if (!confirm('Убрать запись из истории устройства? Файлы останутся на сервере.')) return;
    reset();
    jobs.splice(history.selectedIndex,1);
    persist();
  };
  $('forgetKey').onclick = () => { token.value = ''; reset(); notify = false; $('notifyJob').textContent = 'Включить уведомления'; };
  $('notifyJob').onclick = async () => {
    try {
      notify = !!navigator.serviceWorker && 'Notification' in globalThis &&
        await Notification.requestPermission() === 'granted';
    } catch { notify = false; }
    $('notifyJob').textContent = notify ? 'Уведомления включены' : 'Уведомления недоступны';
  };
  $('fetchResult').onclick = async () => {
    const job = active;
    lock(true);
    statusText('Получаю результат…');
    try {
      const data = await readJob(job.id, token.value.trim(), true);
      if (job.operation === 'render') {
        if (!(data instanceof Blob) || !data.size) throw Error('Пустой видеофайл.');
        if (movie) URL.revokeObjectURL(movie);
        movie = URL.createObjectURL(data);
        const link = $('downloadResult');
        link.href = movie;
        link.download = 'reel-' + job.id + '.mp4';
        link.hidden = false;
        statusText('Сохраните видео на устройстве.');
      } else {
        checkSource(getEdit(),assets,job);
        if (!confirm('Применить распознанный текст к дорожке «' + job.name + '»? Проверьте, что открыт нужный проект.')) {
          statusText('Субтитры готовы.');
          return;
        }
        if (applyCaptions(job.source,data.segments)) {
          dialog.close();
          notice('Проверьте субтитры во вкладке «Текст».');
        }
        statusText('Субтитры готовы.');
      }
    } catch (error) { errorText(error); }
    finally { lock(false); }
  };
  for (const event of ['online','pageshow']) window.addEventListener(event, () => poll?.check());
  document.addEventListener('visibilitychange', () => { if (!document.hidden) poll?.check(); });
}
