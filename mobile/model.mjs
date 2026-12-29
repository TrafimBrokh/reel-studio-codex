// Mobile edits use an integer frame clock. Convert to seconds only at the v2 boundary.
export const fps = 30;
export const formats = {'9:16': [1080, 1920], '1:1': [1080, 1080], '16:9': [1920, 1080]};
export const empty = () => ({name: 'Мой ролик', format: '9:16', cuts: []});
export const length = cut => cut.end - cut.start;
export const total = cuts => cuts.reduce((sum, cut) => sum + length(cut), 0);
export const startOf = (cuts, index) => total(cuts.slice(0, index));

export function locate(cuts, frame) {
  if (!cuts.length) return null;
  let left = Math.max(0, Math.min(total(cuts) - 1, Math.round(frame)));
  for (const [index, cut] of cuts.entries()) {
    if (left < length(cut)) return {index, local: left + cut.start};
    left -= length(cut);
  }
}

function valid(condition) {
  if (!condition) throw new Error('Проверьте параметры проекта и имена файлов.');
}

export function clip(path, seconds) {
  valid(typeof path === 'string' && !/[\\/\x00-\x1f]/.test(path) &&
    /\.(mp4|mov|m4v|webm|mkv|avi|mpg|mpeg|mts|m2ts)$/i.test(path));
  valid(Number.isFinite(seconds) && seconds <= 86400 && Math.round(seconds * fps) > 0);
  const frames = Math.round(seconds * fps);
  return {path, frames, start: 0, end: frames, fit: 'contain', muted: false, volume: 1,
    fade: false, text: '', fontSize: 74, y: 0.72, color: '#ffffff'};
}

export const fadeTime = cut => cut.fade ? Math.min(0.3, length(cut) / fps / 2) : 0;
export const level = cut => cut.muted ? 0 : cut.volume;
export const paths = edit => [...new Set([...edit.cuts.map(c => c.path), ...(edit.bed ? [edit.bed.path] : [])])];

export function soundtrack(path, seconds) {
  valid(typeof path === 'string' && !/[\\/\x00-\x1f]/.test(path) &&
    /\.(wav|m4a|aiff?|flac|ogg|opus|mp3|aac)$/i.test(path));
  valid(Number.isFinite(seconds) && seconds <= 86400 && Math.round(seconds * fps) > 0);
  return {path, frames: Math.round(seconds * fps), start: 0, volume: 0.3};
}

export function split(cuts, frame) {
  const pos = locate(cuts, frame);
  if (!pos || cuts[pos.index].start === pos.local) return false;
  const cut = cuts[pos.index];
  cuts.splice(pos.index, 1, {...cut, end: pos.local}, {...cut, start: pos.local});
  return true;
}

export function captionAt(edit, frame) {
  const cues = edit.captions;
  if (!cues?.length) return;
  let lo = 0, hi = cues.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (cues[mid].to <= frame) lo = mid + 1;
    else hi = mid;
  }
  if (cues[lo]?.from <= frame) return cues[lo];
}

export function project({name, format, cuts, bed, captions}) {
  valid(typeof name === 'string' && name.trim() && name.length <= 120 && Object.hasOwn(formats, format));
  valid(cuts.length && total(cuts) <= fps * 86400);
  const [width, height] = formats[format];
  const clips = [];
  let cursor = 0;
  cuts.forEach((cut, i) => {
    clip(cut.path, cut.frames / fps);
    valid([cut.start, cut.end, cut.frames].every(Number.isInteger) &&
      cut.start >= 0 && cut.end <= cut.frames && length(cut) > 0);
    valid(['cover', 'contain'].includes(cut.fit) && typeof cut.muted === 'boolean');
    valid(typeof cut.text === 'string' && cut.text.length <= 120 && !cut.text.includes('\0'));
    valid([0.2, 0.5, 0.72].includes(cut.y) && /^#[\da-f]{6}$/i.test(cut.color));
    valid(typeof cut.fade === 'boolean' && Number.isFinite(cut.volume) && cut.volume > 0 && cut.volume <= 1);
    valid([50, 74, 96].includes(cut.fontSize));
    const style = {};
    if (cut.mask !== undefined) {
      valid(['circle', 'ellipse', 'rounded'].includes(cut.mask));
      style.mask = cut.mask;
    }
    if (cut.effect !== undefined) {
      valid(['mono', 'warm', 'cool', 'vivid', 'blur'].includes(cut.effect));
      style.effect = cut.effect;
    }
    const timing = {at: cursor / fps, duration: length(cut) / fps};
    if (cut.fade) timing.fadeIn = timing.fadeOut = fadeTime(cut);
    clips.push({kind: 'video', id: 'v' + i, path: cut.path, offset: cut.start / fps,
      ...timing, ...style, track: 0, volume: level(cut), fit: cut.fit});
    if (cut.text.trim()) clips.push({kind: 'text', id: 't' + i, track: 1, ...timing,
      text: cut.text, fontSize: cut.fontSize, y: cut.y, color: cut.color});
    cursor += length(cut);
  });
  const mobile = {version: 1, lengths: cuts.map(cut => cut.frames)};
  // Keep the gain behind a muted clip for the next unmute, without changing old projects.
  if (cuts.some(c => c.muted && c.volume !== 1)) mobile.levels = cuts.map(c => c.volume);
  if (bed) {
    soundtrack(bed.path, bed.frames / fps);
    valid(Number.isInteger(bed.frames) && Number.isInteger(bed.start) && bed.start >= 0 && bed.start < bed.frames);
    valid(Number.isFinite(bed.volume) && bed.volume >= 0 && bed.volume <= 1);
    mobile.audioFrames = bed.frames;
    clips.push({kind: 'audio', id: 'a0', track: 2, path: bed.path, at: 0, offset: bed.start / fps,
      duration: Math.min(cursor, bed.frames - bed.start) / fps, volume: bed.volume});
  }
  if (captions) {
    valid(Array.isArray(captions) && captions.length <= 5000);
    let previous = 0;
    mobile.captions = captions.map(({from,to,text},i) => {
      valid(Number.isInteger(from) && Number.isInteger(to) && from >= previous && from < to && to <= fps*86400);
      valid(typeof text === 'string' && text.trim() && text.length <= 1000 && !text.includes('\0'));
      previous = to;
      if (from < cursor) clips.push({kind:'text', id:'s'+i, track:3, caption:true,
        at:from/fps, duration:(Math.min(to,cursor)-from)/fps, text, y:.85, fontSize:56, color:'#ffffff'});
      return {from,to,text};
    });
  }
  return {version: 2, name, width, height, fps, background: '#0A0B0F', clips, mobile};
}

// Re-open only our subset. Reject desktop changes rather than silently discarding them.
function same(a, b) {
  if (a === b) return true;
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' ||
      Array.isArray(a) !== Array.isArray(b) || Object.keys(a).length !== Object.keys(b).length) return false;
  return Object.keys(a).every(k => Object.hasOwn(b, k) && same(a[k], b[k]));
}

export function reopen(data) {
  if (data?.mobile?.version !== 1 || !Array.isArray(data.clips) || !Array.isArray(data.mobile.lengths))
    throw new Error('Выберите JSON из мобильной версии Reel Studio.');
  const format = Object.keys(formats).find(key => formats[key][0] === data.width && formats[key][1] === data.height);
  const items = new Map(data.clips.map(c => [c.id, c]));
  const cuts = data.mobile.lengths.map((frames, i) => {
    const video = items.get('v' + i), title = items.get('t' + i);
    valid(video);
    const start = Math.round(video.offset * fps);
    const cut = clip(video.path, frames / fps);
    Object.assign(cut, {start, end: start + Math.round(video.duration * fps), fit: video.fit, muted: !video.volume,
      volume: data.mobile.levels?.[i] ?? (video.volume || 1), fade: !!video.fadeIn});
    if (video.mask) cut.mask = video.mask;
    if (video.effect) cut.effect = video.effect;
    if (title) Object.assign(cut, {text: title.text, fontSize: title.fontSize, color: title.color, y: title.y});
    return cut;
  });
  const result = {name: data.name, format, cuts};
  if (data.mobile.captions) result.captions = data.mobile.captions;
  const audio = items.get('a0');
  if (audio) result.bed = {...soundtrack(audio.path, data.mobile.audioFrames / fps),
    volume: audio.volume, start: Math.round(audio.offset * fps)};
  if (!same(project(result), data)) throw new Error('Обнаружены правки настольной версии. Откройте проект на Mac.');
  return result;
}
