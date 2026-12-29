import {captionAt, fadeTime, formats, fps, length, level, paths, project, total} from './model.mjs';

export function outputSize(format, resolution) {
  return formats[format].map(side => Math.round(side * resolution / 1080));
}

export function recordType(recorder, audio) {
  if (!recorder) return null;
  const types = ['video/mp4', audio ? 'video/webm;codecs=vp8,opus' : 'video/webm;codecs=vp8', 'video/webm'];
  return types.find(type => !recorder.isTypeSupported || recorder.isTypeSupported(type)) || null;
}

export function opacity(cut, elapsed) {
  const edge = fadeTime(cut);
  return edge ? Math.max(0, Math.min(1, elapsed / edge, (length(cut) / fps - elapsed) / edge)) : 1;
}

// Use the same layout in the editor and in the captured canvas.
export function title(ctx, cut) {
  if (!cut.text.trim()) return;
  const {width, height} = ctx.canvas;
  const size = cut.fontSize * Math.min(width, height) / 1080;
  ctx.font = 'bold ' + size + 'px Arial, sans-serif';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.strokeStyle = '#101118';
  ctx.lineWidth = size * 0.15;
  ctx.lineJoin = 'round';
  ctx.fillStyle = cut.color;
  const lines = [];
  for (const paragraph of cut.text.split('\n')) {
    let line = '';
    for (const word of paragraph.trim().split(/\s+/)) {
      if (line && ctx.measureText(line + ' ' + word).width > width * 0.86) {
        lines.push(line);
        line = '';
      }
      line = line ? line + ' ' + word : word;
    }
    lines.push(line);
  }
  lines.forEach((line, i) => {
    const y = height * cut.y + (i - (lines.length - 1) / 2) * size * 1.12;
    ctx.strokeText(line, width / 2, y, width * 0.86);
    ctx.fillText(line, width / 2, y, width * 0.86);
  });
}

function visualStyle(cut, video, width, height) {
  const scale = Math.min(width / video.videoWidth, height / video.videoHeight);
  const w = cut.fit === 'contain' ? video.videoWidth * scale : width;
  const h = cut.fit === 'contain' ? video.videoHeight * scale : height;
  const radius = Math.min(w, h);
  const filters = {mono:'grayscale(1)', warm:'sepia(.25) saturate(1.2)',
    cool:'hue-rotate(15deg) saturate(1.1)', vivid:'saturate(1.45) contrast(1.1)',
    blur:'blur(' + (Math.min(width, height) * .012) + 'px)'};
  return {w, h, radius, filter:filters[cut.effect] || 'none'};
}

export function previewStyle(video, cut) {
  video.style.clipPath = video.style.filter = 'none';
  const width = video.clientWidth, height = video.clientHeight;
  if (!width || !height || !video.videoWidth || !video.videoHeight || !cut) return;
  const {w,h,radius,filter} = visualStyle(cut, video, width, height);
  video.style.filter = filter;
  const inset = Math.max(0,(height-h)/2) + 'px ' + Math.max(0,(width-w)/2) + 'px';
  if (cut.mask === 'circle') video.style.clipPath = 'circle(' + radius/2 + 'px)';
  else if (cut.mask === 'ellipse') video.style.clipPath = 'ellipse(' + w/2 + 'px ' + h/2 + 'px)';
  else if (cut.mask === 'rounded' || cut.effect === 'blur')
    video.style.clipPath = 'inset(' + inset + ' round ' + (cut.mask ? radius * .12 : 0) + 'px)';
}

export function writeCaption(ctx, cue) {
  if (!cue) return;
  const alpha = ctx.globalAlpha;
  ctx.globalAlpha = 1;
  title(ctx, {text:cue.text, y:.85, fontSize:56, color:'#ffffff'});
  ctx.globalAlpha = alpha;
}

export function paint(ctx, video, cut, elapsed, cue) {
  const {width, height} = ctx.canvas;
  ctx.globalAlpha = 1;
  ctx.fillStyle = '#0A0B0F';
  ctx.fillRect(0, 0, width, height);
  const fit = cut.fit === 'cover' ? Math.max : Math.min;
  const scale = fit(width / video.videoWidth, height / video.videoHeight);
  const w = video.videoWidth * scale, h = video.videoHeight * scale;
  ctx.globalAlpha = opacity(cut, elapsed);
  if (cut.mask || cut.effect) {
    const {w:bw,h:bh,radius,filter} = visualStyle(cut, video, width, height);
    if ((cut.effect && !('filter' in ctx)) || (cut.mask === 'rounded' && !ctx.roundRect))
      throw Error('Браузер не записывает это оформление. Снимите эффект или экспортируйте на Mac.');
    ctx.save();
    ctx.beginPath();
    if (cut.mask === 'circle') ctx.arc(width/2,height/2,radius/2,0,Math.PI*2);
    else if (cut.mask === 'ellipse') ctx.ellipse(width/2,height/2,bw/2,bh/2,0,0,Math.PI*2);
    else if (cut.mask === 'rounded') ctx.roundRect((width-bw)/2,(height-bh)/2,bw,bh,radius * .12);
    else ctx.rect((width-bw)/2,(height-bh)/2,bw,bh);
    ctx.clip();
    ctx.filter = filter;
  }
  ctx.drawImage(video, (width - w) / 2, (height - h) / 2, w, h);
  if (cut.mask || cut.effect) ctx.restore();
  title(ctx, cut);
  writeCaption(ctx, cue);
}

export function mixer(context, video, audio, output) {
  function connect(element) {
    const gain = context.createGain();
    gain.gain.value = 0;
    context.createMediaElementSource(element).connect(gain);
    gain.connect(output);
    return gain.gain;
  }
  const voice = connect(video), bed = audio && connect(audio);
  return (cut, elapsed, track) => {
    voice.value = level(cut) * opacity(cut, elapsed);
    if (bed) bed.value = track?.volume ?? 0;
  };
}

const nextFrame = () => new Promise(resolve => requestAnimationFrame(resolve));

// Use the media clock for cuts. Pause the recorder across disk seeks and decoder changes.
export async function recordMovie(edit, assets, {canvas, video, audio, resolution, signal, progress}) {
  if (signal.aborted) throw new DOMException('Отменено', 'AbortError');
  project(edit);
  const missing = paths(edit).find(path => !assets.has(path));
  if (missing) throw Error('Выберите исходный файл ' + missing);
  const bed = edit.bed?.volume ? edit.bed : null;
  const sound = !!bed || edit.cuts.some(level);
  const type = recordType(globalThis.MediaRecorder, sound);
  const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
  if (!type || !canvas.captureStream || (sound && !Context))
    throw Error('Запись недоступна. Откройте проект в другом браузере или скачайте JSON для Mac.');
  const frames = total(edit.cuts);
  [canvas.width, canvas.height] = outputSize(edit.format, resolution);
  const ctx = canvas.getContext('2d', {alpha: false});
  const stream = canvas.captureStream(fps);
  let context, recorder, mix, timeout, failure;
  const parts = [];
  let finish;
  const finished = new Promise(resolve => { finish = resolve; });

  function check() {
    if (signal.aborted) throw new DOMException('Отменено', 'AbortError');
    if (failure) throw failure;
    if (video.error || (bed && audio.error)) throw Error('Не удалось прочитать исходный файл.');
    if (context && context.state !== 'running') throw Error('Воспроизведение звука прервано.');
  }
  // An interrupted device can leave play(), seek or the last recorder event pending.
  async function wait(promise) {
    let cancel;
    const halted = new Promise((_, reject) => {
      cancel = () => reject(new DOMException('Отменено', 'AbortError'));
      signal.addEventListener('abort', cancel);
      timeout = setTimeout(() => reject(Error('Нет ответа от браузера. Попробуйте более короткий ролик.')), 15000);
    });
    try { await Promise.race([promise, halted]); }
    finally {
      clearTimeout(timeout);
      signal.removeEventListener('abort', cancel);
    }
    check();
  }
  async function cue(media, url, seconds) {
    if (media.src !== url) {
      media.src = url;
      media.load();
    }
    while (media.readyState < 1) { check(); await nextFrame(); }
    media.currentTime = seconds;
    while (media.seeking || media.readyState < 2) { check(); await nextFrame(); }
  }

  function interrupt() {
    // A hidden tab may stop scheduling animation frames before the next check.
    if (recorder && recorder.state !== 'inactive') recorder.stop();
    video.pause();
    audio.pause();
  }
  signal.addEventListener('abort', interrupt);
  try {
    if (sound) {
      context = new Context();
      const output = context.createMediaStreamDestination();
      mix = mixer(context, video, bed && audio, output);
      stream.addTrack(output.stream.getAudioTracks()[0]);
    }
    recorder = new MediaRecorder(stream, {mimeType: type,
      videoBitsPerSecond: resolution === 1080 ? 8000000 : 4000000});
    recorder.ondataavailable = event => { if (event.data.size) parts.push(event.data); };
    recorder.onerror = () => { failure = Error('Ошибка записи. Попробуйте 720p или другой браузер.'); };
    recorder.onstop = finish;

    // Unlock the same inline players and AudioContext from the export button's gesture.
    video.muted = !sound;
    video.src = assets.get(edit.cuts[0].path).url;
    if (bed) audio.src = assets.get(bed.path).url;
    const prime = media => media.play().then(() => media.pause());
    await wait(Promise.all([context?.resume(), prime(video), bed && prime(audio)]));

    let cursor = 0;
    for (const cut of edit.cuts) {
      const useBed = bed && cursor + bed.start < bed.frames;
      await wait(Promise.all([
        cue(video, assets.get(cut.path).url, cut.start / fps),
        useBed && cue(audio, assets.get(bed.path).url, (bed.start + cursor) / fps)
      ]));
      mix?.(cut, 0, useBed && bed);
      if (cursor) recorder.resume();
      else recorder.start(1000);
      paint(ctx, video, cut, 0, captionAt(edit, cursor));
      await wait(Promise.all([video.play(), useBed && audio.play()]));
      let lastTime = video.currentTime, advanced = performance.now();
      while (true) {
        check();
        if (recorder.state === 'inactive') throw Error('Браузер прервал запись.');
        if (video.currentTime !== lastTime) {
          lastTime = video.currentTime;
          advanced = performance.now();
        } else if (performance.now() - advanced > 10000) throw Error('Воспроизведение остановилось.');
        const elapsed = video.currentTime - cut.start / fps;
        if (video.ended || elapsed >= length(cut) / fps) break;
        mix?.(cut, elapsed, useBed && bed);
        paint(ctx, video, cut, elapsed, captionAt(edit, cursor + Math.floor(elapsed * fps)));
        progress((cursor + elapsed * fps) / frames);
        await nextFrame();
      }
      video.pause();
      audio.pause();
      cursor += length(cut);
      if (cursor < frames) recorder.pause();
    }
    recorder.stop();
    await wait(finished);
    if (!parts.length) throw Error('Запись пуста. Проверьте поддержку формата.');
    const mime = (parts[0].type || recorder.mimeType || type).split(';')[0];
    const extension = mime === 'video/mp4' ? 'mp4' : 'webm';
    progress(1);
    return new File(parts, 'reel-' + Date.now() + '.' + extension, {type: mime});
  } finally {
    failure = Error('Запись завершена.');
    signal.removeEventListener('abort', interrupt);
    interrupt();
    for (const media of [video, audio]) {
      media.removeAttribute('src');
      media.load();
    }
    stream.getTracks().forEach(track => track.stop());
    if (context) context.close().catch(() => {});
  }
}
