(() => {
  const effects = {grain:"Зерно плёнки", vignette:"Виньетка", distortion:"Дисторсия объектива"};
  const names = {
    exposure:"Экспозиция", contrast:"Контраст", saturation:"Насыщенность",
    shadows:"Тени", highlights:"Света", temperature:"Температура", tint:"Оттенок",
    lut_mix:"Сила LUT", ...effects
  };
  const presets = {
    neutral:"Нейтральный", portrait:"Портрет", dusk:"Сумерки", amber:"Янтарь",
    matte:"Матовый", silver:"Серебро"
  };

  async function openGrade() {
    const clip = current();
    if (clip?.kind !== "video" || locked.has(clip.track)) {
      toast("Выберите видеоклип на незаблокированной дорожке", true);
      return;
    }
    pause();
    const before = snapshot();
    const call = (action, options = {}) => request("tool/grade", {project, id:clip.id, action, ...options});
    const info = await call("inspect");
    if (before !== snapshot() || current()?.id !== clip.id) return;
    const fps = project.fps || 30;
    const end = Math.max(0, Math.round(clip.duration * fps) - 1);
    const start = clamp(Math.round((position - clip.at) * fps), 0, end);
    const controls = Object.entries(names).map(([key, title]) => {
      const [, min, max] = info.limits[key];
      return `<label><span>${title} <output style="float:right"></output></span>
        <input type="range" name="${key}" min="${min}" max="${max}" step="0.01"></label>`;
    }).join("");
    const dialog = toolDialog("Цветокоррекция и LUT", `
      <div style="background:#111;border-radius:8px;overflow:hidden">
        <img alt="Оригинал слева, результат справа" hidden style="width:100%;height:clamp(120px,29vh,330px);object-fit:contain">
        <div class="tool-fields" style="text-align:center;padding:6px"><span>Оригинал</span><span>После</span></div>
      </div>
      <fieldset style="border:0;margin:0;padding:0;min-width:0">
        <label class="tool-note">Кадр клипа · <output></output>
          <input name="frame" type="range" min="0" max="${end}" step="1" value="${start}"></label>
        <div class="tool-fields" style="margin-top:14px">
          <label>Стиль<select name="preset">${Object.entries(presets).map(([k,v]) =>
            `<option value="${k}">${v}</option>`).join("")}</select></label>
          <label>3D LUT · до 10 МиБ<input type="file" accept=".cube" name="cube"></label>
        </div>
        <div class="tool-actions" style="margin:5px 0 10px">
          <span class="tool-note" style="overflow-wrap:anywhere;flex:1" data-label></span>
          <button data-clear>Убрать LUT</button>
        </div>
        <div class="tool-fields">${controls}</div>
        <p role="status" class="tool-note"></p>
        <div class="tool-actions">
          <button data-restore ${info.graded ? "" : "hidden"}>Вернуть исходник</button>
          <button class="secondary" data-preview>Сравнить</button>
          <button class="primary" data-apply disabled>Применить</button>
        </div>
      </fieldset>`);
    dialog.style.width = "min(680px,95vw)";
    const get = selector => dialog.querySelector(selector);
    const field = name => get(`[name="${name}"]`);
    const status = get('[role="status"]'), image = get("img"), box = get("fieldset");
    const apply = get("[data-apply]"), frame = field("frame"), preset = field("preset");
    const file = field("cube"), clear = get("[data-clear]");
    let cube = info.lut ? "saved" : null;

    function display() {
      get("label output").textContent = clock(frame.valueAsNumber / fps);
      for (const key of Object.keys(names)) {
        const input = field(key);
        input.closest("label").querySelector("output").textContent = input.valueAsNumber.toFixed(2);
      }
      get("[data-label]").textContent = cube === "saved" ? info.lut : cube?.name || "Без LUT";
      clear.disabled = field("lut_mix").disabled = !cube;
      apply.disabled = true;
      status.textContent = "Параметры изменились. Нажмите «Сравнить» для обновления кадра.";
    }
    function load(settings) {
      preset.value = settings.preset || "neutral";
      for (const key of Object.keys(names)) {
        field(key).value = settings[key] ?? info.presets[preset.value][key] ?? info.limits[key][0];
      }
      display();
    }
    async function run(action) {
      if (box.disabled || !dialog.open || before !== snapshot()) return;
      box.disabled = true;
      const preview = action === "preview";
      status.textContent = preview ? "Готовлю сравнение…" : action === "apply"
        ? "Обрабатываю весь файл. Исходник сохранится." : "Возвращаю исходник…";
      try {
        const settings = {preset:preset.value};
        for (const key of Object.keys(names)) settings[key] = field(key).valueAsNumber;
        const result = await call(action, action === "restore" ? {} :
          {settings, cube, time:frame.valueAsNumber / fps});
        if (!dialog.open || before !== snapshot()) return;
        if (preview) {
          image.src = result.image;
          image.hidden = apply.disabled = false;
          status.textContent = "Показан кадр SDR без эффектов таймлайна. Применение создаст новую копию видео." +
            (settings.grain ? " В видео зерно меняется каждый кадр." : "") +
            (settings.distortion > 0 ? " Проверьте чёрные края кадра." : "");
        } else {
          await importResult(result.project);
          dialog.close();
          toast(action === "restore" ? "Исходник восстановлен" : "Цветокоррекция применена");
        }
      } catch (error) {
        status.textContent = error.message;
        if (preview) image.hidden = apply.disabled = true;
      } finally {
        box.disabled = false;
      }
    }
    load(info.settings);
    preset.onchange = () => {
      const settings = {preset:preset.value, lut_mix:field("lut_mix").valueAsNumber};
      for (const key of Object.keys(effects)) settings[key] = field(key).valueAsNumber;
      load(settings);
    };
    box.oninput = display;
    file.onchange = async () => {
      const selected = file.files[0];
      if (!selected) return;
      box.disabled = true;
      try {
        if (!/\.cube$/i.test(selected.name) || !selected.size || selected.size > 10 * 1024 ** 2)
          throw Error("Выберите файл .cube до 10 МиБ");
        cube = {name:selected.name, text:await selected.text()};
      } catch (error) {
        file.value = "";
        status.textContent = error.message;
        return;
      } finally {
        box.disabled = false;
      }
      display();
      await run("preview");
    };
    clear.onclick = () => { cube = null; file.value = ""; display(); };
    get("[data-preview]").onclick = () => run("preview");
    get("[data-restore]").onclick = () => run("restore");
    apply.onclick = () => run("apply");
    await run("preview");
  }
  registerTool({id:"grade", title:"Цветокоррекция и LUT", group:"Графика", run:openGrade});
})();
