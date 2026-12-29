(() => {
  "use strict";
  async function audioFx() {
    const clip = current();
    if (!clip || !isTimed(clip) || !asset(clip)?.audio)
      return toast("Выберите аудиоклип или видео со звуком", true);
    if (!movable()) return toast("Дорожка заблокирована", true);
    pause();
    const before = snapshot();
    const send = (action, values = {}) =>
      request("tool/audiofx", {project, id: clip.id, action, values, position});
    const {controls, values} = await send("controls");
    if (current() !== clip || before !== snapshot() || !movable()) return;
    const box = toolDialog("Эквалайзер и эффекты звука", `
      <p class="tool-note">${esc(title(clip))} · Срезы выключены при 0 Гц, компрессор при 1∶1.</p>
      <div class="tool-actions">
        <button data-preset="flat">Сбросить настройки</button>
        <button data-preset="voice">Речь</button>
        <button data-preset="room">Малый зал</button>
      </div>
      <div class="tool-fields" style="margin-top:16px">${controls.map(([key, label, min, max, initial, step]) =>
        `<label><span>${esc(label)} <b data-value></b></span>
          <input type="range" name="${key}" min="${min}" max="${max}" step="${step}" value="${initial}">
        </label>`).join("")}</div>
      <p class="tool-note">До 8 с с курсора или начала клипа, до регулировки громкости и фейдов.
        При применении сохранится обработанная копия всего файла.</p>
      <audio controls hidden style="width:100%"></audio>
      <p class="tool-note" role="status" aria-live="polite"></p>
      <div class="tool-actions">
        <button data-action="dry">До</button><button data-action="preview">После</button>
        ${clip.audioFx ? '<button data-action="reset">Убрать эффекты</button>' : ""}
        <button class="primary" data-action="apply">Применить</button>
      </div>`);
    const status = box.querySelector("[role=status]");
    const audio = box.querySelector("audio");
    const inputs = Array.from(box.querySelectorAll("input[type=range]"));
    const buttons = box.querySelectorAll("[data-action],[data-preset]");
    const presets = {
      flat: {}, voice: {highpass: 80, mid: 2, treble: 1, ratio: 3, threshold: -20},
      room: {reverb: 30, decay: 650}
    };
    const read = () => Object.fromEntries(inputs.map(input => [input.name, Number(input.value)]));
    function stop() {
      audio.pause();
      audio.removeAttribute("src");
      audio.hidden = true;
      status.textContent = "";
    }
    function refreshValues() {
      const current = read();
      inputs.forEach((input, i) => {
        input.closest("label").querySelector("[data-value]").textContent = input.value + " " + controls[i][6];
        input.disabled = (["threshold", "attack", "release"].includes(input.name) && current.ratio === 1)
          || (input.name === "decay" && !current.reverb) || (input.name === "delay" && !current.echo);
      });
    }
    function load(params) {
      stop();
      inputs.forEach((input, i) => { input.value = params[input.name] ?? controls[i][4]; });
      refreshValues();
    }
    load(values);
    box.addEventListener("close", stop);
    for (const input of inputs) input.oninput = () => { stop(); refreshValues(); };
    for (const button of buttons) button.onclick = async () => {
      if (button.dataset.preset) return load(presets[button.dataset.preset]);
      const action = button.dataset.action;
      const preview = action === "dry" || action === "preview";
      stop();
      status.textContent = preview ? "Готовим фрагмент…" : "Обрабатываем звук…";
      for (const control of [...buttons, ...inputs]) control.disabled = true;
      try {
        const result = await send(preview ? "preview" : action, action === "dry" || action === "reset" ? {} : read());
        if (!box.open) return;
        if (preview) {
          status.textContent = action === "dry" ? "Исходный звук" : "С эффектами";
          audio.src = result.src;
          audio.hidden = false;
          await audio.play().catch(() => { status.textContent += " · нажмите ▶"; });
        } else {
          if (before !== snapshot() || !movable()) throw Error("Проект изменился. Откройте эффекты заново.");
          await importResult(result.project);
          box.close();
        }
      } catch (error) {
        status.textContent = error.message;
      } finally {
        for (const button of buttons) button.disabled = false;
        refreshValues();
      }
    };
  }
  registerTool({id: "audiofx", title: "Эквалайзер и эффекты звука", group: "Звук", run: audioFx});
})();
