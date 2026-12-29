(() => {
  const title = "Экспорт с настройками";
  const frame = (seconds, fps) => Math.round(seconds * fps + 1e-9);
  async function submit(options) {
    rendering = true;
    buttons();
    $("download").hidden = true;
    try {
      await request("render-options", {project, options});
      exportState({state: "running"});
    } catch (e) {
      exportState({state: "error", error: e.message});
    }
  }

  function run() {
    if (rendering) return toast("Экспорт уже идёт");
    if (!project?.clips.length) return toast("Сначала добавьте клип");
    pause();
    const range = typeof getRange === "function" ? getRange() : null;
    const dialog = toolDialog(title, `
      <div class="tool-fields">
        <label>Фрагмент<select name="scope">
          <option value="all">Весь проект</option>
          <option value="part">${range ? "Выделенный диапазон" : "Задать границы"}</option>
        </select></label>
        <label>Начало, с<input name="start" type="number" min="0" step="any"></label>
        <label>Конец, с<input name="end" type="number" min="0" step="any"></label>
      </div>
      <p class="tool-note" role="status"></p>
      <div class="tool-actions"><button class="primary" type="button" data-export>Экспортировать</button></div>`);
    const field = name => dialog.querySelector(`[name="${name}"]`);
    const output = dialog.querySelector('[role="status"]');
    const button = dialog.querySelector("[data-export]");
    field("scope").value = range ? "part" : "all";
    field("start").value = range?.start ?? 0;
    field("end").value = range?.end ?? length();

    function update() {
      const fps = project.fps || 30;
      const total = frame(length(), fps);
      const part = field("scope").value === "part";
      field("start").disabled = field("end").disabled = !part;
      const start = part ? field("start").valueAsNumber : 0;
      const end = part ? field("end").valueAsNumber : length();
      const first = frame(start, fps), stop = frame(end, fps);
      button.disabled = !(start >= 0 && first < stop && stop <= total);
      if (button.disabled) {
        output.textContent = "Выберите хотя бы один кадр в пределах проекта.";
        return;
      }
      const duration = (stop - first) / fps;
      output.textContent = `${stop - first} кадр. · ${duration.toFixed(3)} с · ${fps} кадр/с` +
        (part ? " · Конечный кадр не входит в файл. Обработка займёт столько же времени, сколько весь проект." : "");
      return part ? {start: first / fps, end: stop / fps} : {};
    }
    dialog.addEventListener("input", update);
    update();
    button.onclick = () => {
      const options = update();
      if (!options || rendering) return;
      dialog.close();
      submit(options);
    };
  }
  registerTool({id: "exports", title, group: "Проект", run});
})();
