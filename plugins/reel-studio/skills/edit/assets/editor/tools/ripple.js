(() => {
  "use strict";
  // Snap absolute boundaries once, matching project.snap_clip at half frames.
  const frame = seconds => Math.floor(seconds * project.fps + .5 + 1e-9);
  const seconds = count => count / project.fps;

  function piece(clip, from, to, total, at) {
    const original = {...clip, duration: seconds(total)};
    if (clip.keyframes?.length)
      original.keyframes = clip.keyframes.map(k => ({...k, t: Math.min(k.t, original.duration)}))
        .sort((a, b) => a.t - b.t);
    const part = trim(original, seconds(from), seconds(to));
    part.at = seconds(at);
    part.duration = seconds(to - from);
    if (from) part.fadeIn = 0;
    if (to < total) {
      part.fadeOut = 0;
      // A partial key exactly at the cut can omit axes still in motion.
      if (original.keyframes?.some(k => k.t > seconds(to))) {
        const last = part.keyframes.at(-1);
        Object.assign(last, transform(original, seconds(to)), {t: part.duration});
      }
    }
    if (isTimed(part) && (part.offset > 86400 || part.offset >= asset(clip)?.duration))
      throw Error("После разреза начало фрагмента выходит за пределы файла.");
    return part;
  }

  // Remove [start, end) or open a gap at start. Times here are frame counts.
  function ripple(start, end, gap, source, track) {
    if (![start, end, gap].every(Number.isSafeInteger) || start < 0 || end < start ||
        end > frame(length()) || gap < 0 || (start === end && !gap) || seconds(gap) > 86400)
      throw Error("Выберите интервал не короче одного кадра в пределах таймлайна.");
    if (source && (!Number.isInteger(track) || track < 0 || track > 31 || locked.has(track)))
      throw Error("Выберите незаблокированную дорожку.");
    if (source && isTimed(source) && gap > Math.max(1, frame(source.duration)))
      throw Error("Вставка длиннее исходного файла.");

    const delta = gap - (end - start);
    const clips = [];
    let moved = false;
    for (const clip of project.clips) {
      const first = frame(clip.at), last = frame(clip.at + clip.duration);
      if (locked.has(clip.track) || last <= start) {
        clips.push(clip);
        continue;
      }
      moved = true;
      if (first >= end) {
        clips.push({...clip, at: seconds(first + delta)});
        continue;
      }
      const total = last - first;
      if (first < start) clips.push(piece(clip, 0, start - first, total, first));
      if (last > end) {
        const tail = piece(clip, end - first, total, total, start + gap);
        if (first < start) tail.id = uid();
        clips.push(tail);
      }
    }
    if (!moved && !source)
      throw Error("После начала интервала нет клипов на незаблокированных дорожках.");

    const inserted = source && {
      id: uid(), kind: source.kind, path: source.path, track,
      at: seconds(start), duration: seconds(gap)
    };
    if (inserted) clips.push(inserted);
    const markers = project.markers?.flatMap(marker => {
      const at = frame(marker.at);
      if (at < start) return [marker];
      return at < end ? [] : [{...marker, at: seconds(at + delta)}];
    });
    if (clips.some(c => c.at > 86400) || markers?.some(m => m.at > 172800))
      throw Error("Сдвиг выходит за допустимые границы проекта.");

    edit(() => {
      project.clips = clips;
      if (markers) project.markers = markers;
      selected = inserted?.id ?? (current() ? selected : null);
      position = seconds(start);
    });
    clearRange();
  }

  function dialog(title, fields, note, action, apply) {
    const box = toolDialog(title, `<form>
      <div class="tool-fields">${fields}</div>
      <p class="tool-note">${note} Заблокированные дорожки останутся на месте.</p>
      <p role="alert" hidden></p>
      <div class="tool-actions"><button type="submit" class="primary">${action}</button></div>
    </form>`);
    const form = box.querySelector("form");
    form.onsubmit = event => {
      event.preventDefault();
      try {
        apply(form.elements);
        box.close();
      } catch (error) {
        const message = box.querySelector('[role="alert"]');
        message.hidden = false;
        message.textContent = error.message;
      }
    };
    return form.elements;
  }

  function insert() {
    pause();
    const at = frame(position);
    const files = assets.map((a, i) => `<option value="${i}">${esc(a.name)}</option>`);
    const tracks = [], next = Math.max(extraTrack, topTrack()) + 1, preferred = current()?.track;
    for (let n = 0; n < 32; n++) {
      if (locked.has(n)) continue;
      const name = project.trackSettings?.[n]?.name;
      tracks.push(`<option value="${n}" ${n === preferred ? "selected" : ""}>${n+1} ${esc(name)}</option>`);
      if (n >= next) break;
    }
    if (!tracks.length) return toast("Разблокируйте дорожку для вставки.", true);
    const fields = dialog("Вставить со сдвигом", `
      <label>Медиа<select name="source"><option value="-1">Пустой интервал</option>${files.join("")}</select></label>
      <label>Дорожка<select name="track">${tracks.join("")}</select></label>
      <label>Длительность, с<input name="duration" type="number" step="any" min="0" max="86400" value="1" required></label>`,
      `С ${clock(seconds(at))} клипы и маркеры сдвинутся вправо. Файл вставится с начала.`,
      "Вставить", ({source, duration, track}) => {
        ripple(at, at, frame(+duration.value), assets[+source.value], +track.value);
      });
    fields.track.disabled = true;
    fields.source.onchange = () => {
      const a = assets[+fields.source.value];
      fields.track.disabled = !a;
      fields.duration.value = a ? pretty(seconds(Math.max(1, frame(a.duration))), 5) : 1;
    };
  }

  function remove() {
    pause();
    const range = getRange(), clip = current();
    const choices = [];
    if (range) choices.push({...range, label: "Диапазон"});
    if (clip && !locked.has(clip.track))
      choices.push({start: clip.at, end: clip.at + clip.duration, label: "Выбранный клип"});
    if (!choices.length) return toast("Задайте диапазон или выберите незаблокированный клип.", true);
    const options = choices.map(({start, end, label}, i) =>
      `<option value="${i}">${label} · ${clock(start)} – ${clock(end)}</option>`);
    dialog("Удалить со сдвигом", `<label>Интервал<select name="span">${options.join("")}</select></label>`,
      "Интервал будет вырезан на всех незаблокированных дорожках. Маркеры внутри исчезнут, клипы и маркеры справа сдвинутся влево.",
      "Удалить интервал", ({span}) => {
        const {start, end} = choices[+span.value];
        ripple(frame(start), frame(end), 0);
      });
  }

  registerTool({id: "ripple-insert", title: "Вставить со сдвигом", group: "Монтаж", run: insert});
  registerTool({id: "ripple-delete", title: "Удалить со сдвигом", group: "Монтаж", run: remove});
})();
