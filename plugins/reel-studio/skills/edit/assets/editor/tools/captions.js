"use strict";
(() => {
  function insert(words, i, fps, limit, position, splitAt = null) {
    const w = words[i], split = splitAt !== null;
    const frame = t => Math.round(t * fps);
    let start = w ? frame(w.end) : Math.min(limit - 1, frame(position));
    let end = Math.min(words[i + 1] ? frame(words[i + 1].start) : limit, start + Math.ceil(.35 * fps));
    let text = "";
    if (split || end <= start) {
      const first = frame(w.start), last = frame(w.end);
      if (last - first < 2) throw Error("Нет свободного кадра. Сократите соседнее слово.");
      if (split) {
        const left = w.text.slice(0, splitAt).trim();
        text = w.text.slice(splitAt).trim();
        if (!left || !text) throw Error("Поставьте курсор внутри слова или между словами.");
        w.text = left;
      }
      start = Math.round((first + last) / 2);
      end = last;
      w.end = start / fps;
    }
    const next = {text, start:start / fps, end:end / fps};
    if (w?.speaker !== undefined) next.speaker = w.speaker;
    words.splice(i + 1, 0, next);
    return i + 1;
  }

  function join(words, i) {
    const w = words[i], next = words[i + 1];
    const text = (w.text + " " + next.text).trim();
    if (text.length > 256) throw Error("Слишком длинная надпись.");
    w.text = text;
    w.end = next.end;
    if (next.accent) w.accent = true;
    words.splice(i + 1, 1);
  }

  function check(words, fps, limit) {
    const frame = t => Math.round(t * fps);
    return words.findIndex((w, i) => !w.text.trim() || !(w.start >= 0 && frame(w.end) > frame(w.start)
      && frame(w.end) <= limit && (!i || frame(w.start) >= frame(words[i - 1].end))));
  }

  async function openCaptions() {
    const before = snapshot(), old = project.clips.some(c => c.karaoke);
    const call = (action, data = {}) => request("tool/captions", {project, action, ...data});
    const {words:initial, style, limit, warning, font} = await call("load");
    if (before !== snapshot()) throw Error("Монтаж изменился. Откройте субтитры заново.");
    const fps = project.fps, focus = current();
    const d = toolDialog("Субтитры по словам", `
      <fieldset style="border:0;margin:0;padding:0;min-width:0">
        <details data-source>
          <summary>Распознавание и импорт</summary>
          <div class="tool-fields" style="margin-top:12px">
            <label>Источник речи<select data-track><option value="">Весь микс</option></select></label>
            <label>Язык<input data-lang placeholder="Авто · ru, en, uk…" maxlength="3"></label>
          </div>
          <p class="tool-note">Распознавание работает локально после установки модели. Новый текст заменит слова в этом окне, оформление сохранится.</p>
          <div class="tool-actions">
            <input data-file type="file" accept=".json,application/json" hidden>
            <button data-import>Открыть слова JSON</button>
            <button data-speech class="secondary">Распознать речь</button>
          </div>
        </details>
        <p data-hint class="tool-note"></p>
        <div data-list class="scroll" style="max-height:155px;display:flex;flex-wrap:wrap;gap:4px"></div>
        <div data-controls style="margin-top:12px">
          <div class="tool-fields">
            <label style="grid-column:1/-1">Слово<input data-text maxlength="256"></label>
            <label>Начало, с<input data-start type="number" step="any" min="0"></label>
            <label>Конец, с<input data-end type="number" step="any" min="0"></label>
            <div class="pair"><button data-step="start,-1">− кадр</button><button data-step="start,1">+ кадр</button></div>
            <div class="pair"><button data-step="end,-1">− кадр</button><button data-step="end,1">+ кадр</button></div>
            <label><span><input data-break type="checkbox"> Новая фраза</span></label>
            <label><span><input data-accent type="checkbox"> Акцент на слове</span></label>
          </div>
        </div>
        <div class="tool-actions">
          <button data-delete>Удалить</button>
          <button data-split>Разделить</button>
          <button data-join>Соединить</button>
          <button data-add class="secondary">+ Слово</button>
        </div>
        <details style="margin-top:14px">
          <summary>Оформление и шрифт</summary>
          <div class="tool-fields" style="align-items:end;margin-top:12px">
            <label>Шрифт<select data-font><option value="">Стандартный</option></select></label>
            <input data-font-file type="file" accept=".ttf,.otf" hidden>
            <button data-upload class="secondary">Загрузить шрифт</button>
          </div>
          <p class="tool-note">TTF или OTF до 8 МБ. Выбранный файл скопируется в папку проекта.</p>
          <div class="tool-fields" style="margin-top:12px">
            <label>Цвет текста<input data-style="color" type="color"></label>
            <label>Подсветка<input data-style="highlight" type="color"></label>
            <label>Обводка<input data-style="stroke" type="color"></label>
            <label>Акцент<input data-style="emphasis_color" type="color"></label>
            <label>Слов во фразе<input data-style="group" type="number" min="1" max="8"></label>
            <label>Размер, %<input data-style="size" data-scale="100" type="number" min="2" max="20" step="any"></label>
            <label>Позиция сверху, %<input data-style="y" data-scale="100" type="number" min="10" max="90" step="any"></label>
            <label>Размер акцента, %<input data-style="emphasis_size" data-scale="100" type="number" min="105" max="160" step="any"></label>
            <label><span><input data-style="uppercase" type="checkbox"> Прописные буквы</span></label>
            <label><span><input data-style="pop" type="checkbox"> Анимация акцента</span></label>
            <label><span><input data-style="emphasis" type="checkbox"> Автоакценты</span></label>
            <label><span><input data-style="hold" type="checkbox"> Подсветка до следующего слова</span></label>
            <label style="grid-column:1/-1">Слова с акцентом через пробел<input data-style="keywords"></label>
          </div>
        </details>
        ${old ? '<p class="tool-note">Обновление заменит все клипы пословной подсветки, включая ручные изменения этих изображений. Остальные клипы сохранятся.</p>' : ''}
        <div class="tool-actions">
          <button data-preview>Пример фразы</button>
          <button data-apply class="primary">${old ? "Обновить подсветку" : "Добавить субтитры"}</button>
        </div>
        <img hidden data-sample alt="Образец подсветки выбранного слова" style="display:block;width:100%;margin-top:12px;background:#101114;border-radius:8px">
      </fieldset>
      <p class="tool-note" role="status" aria-live="polite"></p>`);
    const get = name => d.querySelector("[data-" + name + "]");
    const status = d.querySelector("[role=status]"), list = get("list"), text = get("text");
    const tell = msg => {status.textContent = msg; if (msg) status.scrollIntoView({block:"nearest"});};
    let words = initial, index = -1;
    const fonts = get("font"), sample = get("sample");
    function useFont(face) {
      if (![...fonts.options].some(o => o.value === face.key)) fonts.add(new Option(face.label, face.key));
      fonts.value = face.key;
      sample.hidden = true;
    }
    if (font) useFont(font);
    d.addEventListener("input", () => {sample.hidden = true;});
    get("upload").onclick = () => get("font-file").click();
    get("font-file").onchange = () => run("Проверяем шрифт…", async () => {
      const file = get("font-file").files[0];
      if (!file) return;
      get("font-file").value = "";
      if (file.size > 8 * 1024**2) throw Error("Выберите шрифт до 8 МБ.");
      const encoded = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(Error("Не удалось прочитать файл."));
        reader.readAsDataURL(file);
      });
      if (d.open) useFont(await call("font", {name:file.name, encoded}));
    });
    const nearest = () => {
      const t = focus?.karaoke ? focus.at : position;
      const i = words.findIndex(w => w.end > t);
      return i < 0 ? words.length - 1 : i;
    };
    const tracks = [...new Set(project.clips.filter(c => asset(c)?.audio).map(c => c.track))];
    for (const n of tracks.sort((a,b) => a-b)) {
      const name = project.trackSettings?.[n]?.name || "Дорожка " + (n + 1);
      get("track").add(new Option(name, String(n), false, n === focus?.track));
    }
    get("source").open = !words.length;
    get("speech").disabled = !tracks.length;
    for (const field of d.querySelectorAll("[data-style]")) {
      const key = field.dataset.style, scale = Number(field.dataset.scale || 1);
      if (field.type === "checkbox") field.checked = style[key];
      else if (field.type === "number") field.value = pretty(style[key] * scale, 6);
      else field.value = key === "keywords" ? style[key].join(" ") : style[key];
      field.oninput = () => {
        if (field.type === "checkbox") style[key] = field.checked;
        else if (field.type === "number") style[key] = field.valueAsNumber / scale;
        else style[key] = key === "keywords" ? field.value.trim().split(/\s+/).filter(Boolean) : field.value;
      };
    }

    function label(i) {
      const w = words[i], b = list.children[i];
      b.textContent = (w.breakBefore ? "¶ " : "") + (w.accent ? "★ " : "") + (w.text || "…");
      b.title = pretty(w.start) + " – " + pretty(w.end) + " с";
    }
    function select(i, focusText = false) {
      sample.hidden = true;
      list.children[index]?.classList.remove("active");
      index = i;
      const w = words[i];
      get("controls").hidden = !w;
      for (const key of ["delete","split","apply","preview"]) get(key).disabled = !w;
      get("join").disabled = !w || !words[i+1];
      get("hint").textContent = w ? `Слово ${i+1} из ${words.length} · ${fps} кадр/с · до ${pretty(limit/fps)} с`
        : "Распознайте речь или добавьте первое слово у курсора.";
      if (!w) return;
      if (style.hold) get("hint").textContent += " · подсветка до следующего слова";
      const b = list.children[i];
      b.classList.add("active");
      b.scrollIntoView({block:"nearest"});
      text.value = w.text;
      for (const key of ["start", "end"]) get(key).value = Number.isFinite(w[key]) ? pretty(w[key],6) : "";
      get("break").checked = !!w.breakBefore;
      get("accent").checked = !!w.accent;
      if (focusText) {text.focus(); text.select();}
    }
    function redraw(i) {
      list.replaceChildren();
      words.forEach((w, j) => {
        const b = document.createElement("button");
        b.className = "subtle";
        b.style.cssText = "max-width:100%;overflow-wrap:anywhere;white-space:normal";
        b.onclick = () => select(j, true);
        list.append(b);
        label(j);
      });
      select(i);
    }
    text.oninput = () => {words[index].text = text.value; label(index);};
    for (const key of ["start", "end"]) {
      get(key).oninput = () => {words[index][key] = get(key).valueAsNumber; label(index);};
    }
    d.querySelectorAll("[data-step]").forEach(b => b.onclick = () => {
      const [key, delta] = b.dataset.step.split(",");
      const t = words[index][key] || 0;
      words[index][key] = clamp(Math.round(t * fps) + Number(delta), 0, limit) / fps;
      label(index);
      select(index);
    });
    get("break").onchange = e => {words[index].breakBefore = e.target.checked; label(index);};
    get("accent").onchange = e => {words[index].accent = e.target.checked; label(index);};
    get("delete").onclick = () => {words.splice(index, 1); redraw(Math.min(index, words.length - 1));};
    get("join").onclick = () => {try {join(words, index); redraw(index);} catch (e) {tell(e.message);}};
    for (const action of ["split", "add"]) get(action).onclick = () => {
      try {
        const i = insert(words, index, fps, limit, position, action === "split" ? text.selectionStart : null);
        redraw(i);
        text.focus();
        text.select();
        tell("");
      } catch (e) {tell(e.message);}
    };

    async function run(message, fn) {
      const box = d.querySelector("fieldset");
      box.disabled = true;
      tell(message);
      try {
        await fn();
        tell("");
      } catch (e) {tell(e.message);}
      finally {box.disabled = false;}
    }
    function load(result) {
      if (!d.open) return;
      words = result.words;
      get("source").open = false;
      redraw(nearest());
    }
    get("speech").onclick = () => run("Распознаём речь на этом компьютере…", async () => {
      const track = get("track").value;
      load(await call("transcribe", {track:track === "" ? null : Number(track), language:get("lang").value.trim().toLowerCase()}));
    });
    get("import").onclick = () => get("file").click();
    get("file").onchange = () => run("Читаем слова…", async () => {
      const file = get("file").files[0];
      if (!file) return;
      get("file").value = "";
      if (file.size > 12 * 1024**2) throw Error("Выберите JSON до 12 МБ.");
      load(await call("import", {words:JSON.parse(await file.text())}));
    });
    get("preview").onclick = () => run("Готовим пример…", async () => {
      const result = await call("preview", {words, style, index, font:fonts.value});
      sample.src = "data:image/png;base64," + result.png;
      sample.hidden = false;
      sample.scrollIntoView({block:"nearest"});
    });
    get("apply").onclick = () => {
      const invalid = check(words, fps, limit);
      if (invalid >= 0) {
        select(invalid);
        tell("Проверьте текст и время слова №" + (invalid+1) + ". Нужен хотя бы один кадр без наложения.");
        return;
      }
      if (!d.querySelector("fieldset input:invalid")) {
        return run("Готовим подсветку…", async () => {
          const result = await call("apply", {words, style, font:fonts.value, replace:old, locked:[...locked]});
          if (!d.open) return;
          if (snapshot() !== before) throw Error("Монтаж изменился. Повторите правку.");
          await importResult(result.project);
          const at = snapTime(words[index].start);
          const clip = project.clips.find(c => c.karaoke && Math.abs(c.at-at) < .5/fps);
          d.close();
          if (clip) choose(clip.id);
          seek(at);
          toast("Субтитры обновлены");
        });
      }
      tell("Проверьте параметры оформления.");
    };
    redraw(nearest());
    tell(warning);
  }
  registerTool({id:"captions", title:"Субтитры по словам", group:"Графика", run:openCaptions});
})();
