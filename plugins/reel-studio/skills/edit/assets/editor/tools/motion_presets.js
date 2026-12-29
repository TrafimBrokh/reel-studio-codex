(() => {
  const title = "Пресеты движения";
  function run() {
    const clip = current();
    if (!clip || clip.kind === "audio") return toast("Выберите видео, изображение или текст.");
    if (locked.has(clip.track)) return toast("Сначала разблокируйте дорожку.");
    pause();
    const dialog = toolDialog(title, `
      <p class="tool-note">Сохраните движение выбранного клипа для других проектов. Пресет заменит положение, масштаб, поворот, прозрачность, ключевые кадры и плавные переходы изображения и звука. Время подстроится под длину клипа.</p>
      <div class="tool-fields">
        <label>Имя нового пресета<input name="preset" maxlength="63" placeholder="Например, Наезд"></label>
      </div>
      <div class="tool-actions"><button type="button" data-store>Сохранить движение</button></div>
      <div class="tool-fields"><label>Мои пресеты<select name="saved"></select></label></div>
      <p class="tool-note" role="status"></p>
      <div class="tool-actions"><button type="button" class="primary" data-apply disabled>Применить к клипу</button></div>`);
    const save = dialog.querySelector("[data-store]");
    const apply = dialog.querySelector("[data-apply]");
    const name = dialog.querySelector("[name=preset]");
    const saved = dialog.querySelector("[name=saved]");
    const status = dialog.querySelector("[role=status]");
    async function perform(action, value) {
      save.disabled = apply.disabled = true;
      status.textContent = "";
      try {
        if (clip !== current() || locked.has(clip.track)) throw Error("Выберите клип заново.");
        const result = await request("tool/motion_presets", {action, project, name: value, clip: clip.id});
        if (!dialog.open) return;
        if (action === "list") {
          for (const item of result.names) saved.add(new Option(item, item));
          if (!saved.length) status.textContent = "Пока нет сохранённых пресетов.";
        } else if (action === "save") {
          saved.add(new Option(result.name, result.name));
          saved.value = result.name;
          name.value = "";
          status.textContent = "Пресет сохранён на этом компьютере.";
        } else {
          if (clip !== current() || locked.has(clip.track)) throw Error("Выберите клип заново.");
          edit(() => Object.assign(clip, result.motion));
          dialog.close();
        }
      } catch (error) {
        status.textContent = error.message;
      } finally {
        save.disabled = false;
        apply.disabled = !saved.length;
      }
    }
    save.onclick = () => {
      const value = name.value.trim();
      if (!/^[\p{L}\p{N}_-]{1,63}$/u.test(value)) {
        status.textContent = "Используйте буквы, цифры, дефис или подчёркивание.";
        return;
      }
      perform("save", value);
    };
    apply.onclick = () => perform("apply", saved.value);
    perform("list");
  }
  registerTool({id: "motion-presets", title, group: "Графика", run});
})();
