(() => {
  "use strict";
  let active = null;
  const call = (action, options = {}) => request("tool/profiles", {project, action, ...options});
  const refreshProfiles = async () => {
    const state = await call("current");
    active = state.active;
    return state.channels;
  };

  // Only successful saves can generate this event. The server independently checks
  // both the saved project and the per-project opt-in before touching the history.
  window.addEventListener("reel:saved", async event => {
    const target = active;
    if (!target?.autoLearn) return;
    try {
      const row = await call("saved", {project: JSON.parse(event.detail), channel: target.channel});
      if (active === target) active = row;
    } catch (error) {
      toast("Проект сохранён. Не удалось обновить стиль. " + error.message, true);
    }
  });

  window.addEventListener("reel:new-clip", ({detail: clip}) => {
    if (!active?.autoStyle || project.trackSettings?.[clip.track]?.hidden) return;
    const style = active.style;
    if (clip.kind === "video" || clip.kind === "image") {
      if (style.effect) clip.effect = style.effect;
      if (style.fit) clip.fit = style.fit;
    } else if (clip.kind === "text") {
      const role = clip.caption ? "caption" : "title";
      if (!style[role + "Color"]) return;
      clip.color = style[role + "Color"];
      if (style[role + "Style"]) clip.titleStyle = {...style[role + "Style"]};
      const edge = Math.min(project.width, project.height);
      clip.fontSize = Math.max(1, Math.min(1200, Math.round(edge * style[role + "Size"])));
      if (clip.caption && !clip.keyframes?.some(k => k.y !== undefined)) clip.y = style.captionY;
    }
  });

  const labels = {
    background:"Фон", shotSeconds:"Длина кадра", effect:"Эффект", fit:"Размер кадра",
    titleColor:"Цвет заголовков", titleSize:"Размер заголовков",
    titleStyle:"Шрифт заголовков", captionStyle:"Шрифт субтитров",
    captionColor:"Цвет субтитров", captionSize:"Размер субтитров", captionY:"Высота субтитров"
  };
  const names = {warm:"тёплый", cool:"холодный", mono:"ч/б", none:"без эффекта", vivid:"яркий",
    blur:"размытие", cover:"заполнить", contain:"вписать"};
  function value(key, v) {
    if (key.endsWith("Style")) return v.family + (v.bold ? " жирный" : " обычный")
      + ", обводка " + pretty(100*v.outline,1) + "%, тень " + pretty(100*v.shadow,1) + "%";
    if (key === "shotSeconds") return pretty(v) + " с";
    if (key === "captionY") return pretty(v * 100, 1) + "%";
    if (key.endsWith("Size")) return Math.max(1, Math.min(1200,
      Math.round(v * Math.min(project.width, project.height)))) + " пкс";
    return names[v] || v;
  }
  function summary(row) {
    const lines = ["Сохранённых примеров — " + row.samples];
    for (const [k,v] of Object.entries(row.style)) lines.push(labels[k] + " · " + value(k,v));
    if (row.recent.length) lines.push("", "Последние изменения в примерах");
    for (const item of row.recent) {
      const edits = Object.entries(item.changes).map(([k, [a,b]]) =>
        labels[k] + " " + value(k,a) + " → " + value(k,b));
      lines.push(new Date(item.learned).toLocaleDateString("ru") + " · " + edits.join(", "));
    }
    return lines.join("\n");
  }

  async function openProfiles() {
    const channels = await refreshProfiles();
    const d = toolDialog("Стиль канала", `
      <p class="tool-note" data-active></p>
      <form class="tool-fields">
        <label>Канал<input required maxlength="128" list="studio-channels" placeholder="Название канала"></label>
        <datalist id="studio-channels"></datalist>
        <button>Открыть или создать</button>
      </form>
      <section hidden>
        <p data-view class="tool-note"></p>
        <label>Любимые авторы<input data-creators placeholder="@name, @studio"></label>
        <p><label><input type="checkbox" data-learn> Запоминать стиль при сохранении проекта</label></p>
        <p><label><input type="checkbox" data-style> Оформлять новые клипы и заголовки</label></p>
        <p class="tool-note">Обе настройки действуют только для этого файла. Включение любого режима отключит предыдущий канал. Примеры и авторы хранятся на этом компьютере.</p>
        <div class="tool-actions">
          <button data-reset>Удалить профиль</button>
          <button data-save>Сохранить настройки</button>
        </div>
        <p><label><input type="checkbox" data-pace> Сократить длинные кадры до обычной длины</label></p>
        <p class="tool-note">Темп можно менять только у непрерывного ряда без звука, титров, анимации и маркеров. Оформление можно отменить через ⌘Z.</p>
        <div class="tool-actions">
          <button data-accept>Запомнить этот монтаж</button>
          <button data-apply class="primary">Применить стиль</button>
        </div>
      </section>
      <p role="status" class="tool-note"></p>`);
    const get = selector => d.querySelector(selector);
    const field = get("form input"), panel = get("section"), status = get("[role=status]");
    const learn = get("[data-learn]"), style = get("[data-style]"), creators = get("[data-creators]");
    const banner = () => {
      get("[data-active]").textContent = active ? "Для этого проекта включён канал «" + active.channel + "»."
        : "Автоматические режимы выключены. Выберите канал или введите новое название.";
    };
    const suggest = list => get("datalist").replaceChildren(...list.map(name => new Option(name, name)));
    function show(row, updateSettings = true) {
      field.value = row.channel;
      if (updateSettings) {
        learn.checked = row.autoLearn;
        style.checked = row.autoStyle;
        creators.value = row.creators.join(", ");
        get("[data-pace]").checked = false;
      }
      get("[data-pace]").disabled = !row.style.shotSeconds;
      get("[data-apply]").disabled = !row.samples;
      get("[data-view]").textContent = summary(row);
      panel.hidden = false;
    }
    let busy = false;
    async function run(fn) {
      if (busy) return;
      busy = true;
      status.textContent = "Обновление…";
      get(".tool-body").inert = true;
      try {
        const finish = await fn(field.value.trim());
        if (d.open) status.textContent = finish || "";
      } catch (error) {
        status.textContent = error.message;
      } finally {
        get(".tool-body").inert = false;
        busy = false;
      }
    }
    let loaded = active;
    banner();
    suggest(channels);
    if (active) show(active);
    field.oninput = () => { panel.hidden = true; status.textContent = ""; };
    get("form").onsubmit = event => {
      event.preventDefault();
      run(async channel => {
        loaded = await call("inspect", {channel});
        show(loaded);
      });
    };
    get("[data-save]").onclick = () => run(async channel => {
      loaded = await call("configure", {channel, creators:creators.value.split(/[,\s]+/).filter(Boolean),
        autoLearn:learn.checked, autoStyle:style.checked});
      suggest(await refreshProfiles());
      banner();
      show(loaded);
      return "Настройки сохранены.";
    });
    get("[data-accept]").onclick = () => run(async channel => {
      const count = loaded.samples;
      loaded = await call("accept", {channel});
      if (active?.channel === channel) active = loaded;
      show(loaded, false);
      if (count === loaded.samples && count < 50) return "Этот монтаж уже есть в профиле.";
      return "Стиль запомнен.";
    });
    get("[data-reset]").onclick = () => run(async channel => {
      if (!window.confirm("Удалить все примеры, авторов и настройки канала «" + channel + "» во всех проектах?")) return;
      await call("reset", {channel, confirm:true});
      suggest(await refreshProfiles());
      banner();
      panel.hidden = true;
      field.value = "";
      return "Профиль удалён.";
    });
    get("[data-apply]").onclick = () => run(async channel => {
      const before = snapshot();
      const result = await call("apply", {channel, locked:[...locked], pace:get("[data-pace]").checked});
      if (!d.open) return;
      if (before !== snapshot()) throw Error("Монтаж изменился. Повторите операцию.");
      edit(() => { project = result.project; });
      d.close();
      toast("Стиль применён");
    });
  }
  registerTool({id:"profiles", group:"Проект", title:"Стиль канала", run:openProfiles});
  refreshProfiles().catch(error => toast("Не удалось открыть стили. " + error.message, true));
})();
