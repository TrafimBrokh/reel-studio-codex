import {fps, length, startOf, total} from './model.mjs';

// Recognition and SRT are in original source seconds. The editable caption
// track uses absolute timeline frames and leaves manually authored titles alone.
export function captionsFor(edit, source, segments) {
  const bed = source === 'a0';
  if (!bed && !/^v\d+$/.test(source)) throw Error('Выберите источник речи.');
  const index = +source.slice(1);
  const target = bed ? edit.bed : edit.cuts[index];
  if (!target || !Array.isArray(segments) || segments.length > 5000)
    throw Error('Проверьте дорожку и файл субтитров.');
  const at = bed ? 0 : startOf(edit.cuts, index);
  const limit = at + (bed ? Math.min(total(edit.cuts),target.frames-target.start) : length(target));
  const result = [];
  let previous = at;
  for (const {start,end,text} of segments) {
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start ||
        typeof text !== 'string' || text.length > 1000 || text.includes('\0'))
      throw Error('Проверьте текст и время субтитров.');
    const from = Math.max(previous, at + Math.round(start * fps) - target.start);
    const to = Math.min(limit, at + Math.round(end * fps) - target.start);
    if (to <= from || !text.trim()) continue;
    result.push({from, to, text:text.trim()});
    previous = to;
  }
  if (!result.length) throw Error('На выбранном участке нет субтитров.');
  // Retain cues on other clips when transcribing one clip at a time.
  if (!bed) result.push(...(edit.captions || []).filter(c => c.to <= at || c.from >= limit));
  if (result.length > 5000) throw Error('Максимум 5000 субтитров.');
  return result.sort((a,b) => a.from - b.from);
}

export function parseSrt(text) {
  return text.replace(/\r/g,'').trim().split(/\n[ \t]*\n+/).map(block => {
    const lines = block.split('\n');
    if (/^\d+$/.test(lines[0].trim())) lines.shift();
    const parts = lines.shift().trim().split(/\s*-->\s*/);
    function seconds(time) {
      const match = /^(\d+):([0-5]\d):([0-5]\d)[,.](\d{3})$/.exec(time);
      if (!match) throw Error('Выберите SRT в кодировке UTF-8.');
      return +match[1]*3600 + +match[2]*60 + +match[3] + +match[4]/1000;
    }
    return {start:seconds(parts[0]),end:seconds(parts[1]),text:lines.join('\n')};
  });
}
