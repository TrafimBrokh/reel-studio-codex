(() => {
  const title = "Экспорт с настройками";
  const frame = (seconds, fps) => Math.round(seconds * fps + 1e-9);
  const names = {
    reels: "Instagram Reels", shorts: "YouTube Shorts", tiktok: "TikTok",
    youtube: "YouTube", preview: "Черновик", master: "Высокий битрейт"
  };

  function hasGain(clip, fps) {
    // Match the mixer. A key at sample zero replaces the base level, and the
    // last value at a sample wins even when other channels have keys there.
    const keys = (clip.keyframes || []).filter(k => k.volume !== undefined);
    if (!keys.length) return (clip.volume ?? 1) > 0;
    const duration = (frame(clip.at + clip.duration, fps) - frame(clip.at, fps)) / fps;
    const levels = new Map([[0, clip.volume ?? 1]]);
    const time = k => Math.min(k.t, duration);
    for (const key of keys.sort((a, b) => time(a) - time(b))) {
      const sample = time(key) * 48000;
      // Python rounds exact half samples to the even integer.
      const index = sample % 2 === .5 ? Math.floor(sample) : Math.round(sample);
      levels.set(index, key.volume);
    }
    return Array.from(levels.values()).some(level => level > 0);
  }

  function hasAudio(fps) {
    const states = project.trackSettings || {};
    const solo = project.clips.some(c => states[c.track]?.solo);
    return project.clips.some(c => {
      const row = states[c.track] || {};
      return (c.kind === "audio" || (c.kind === "video" && asset(c)?.audio)) &&
        !row.mute && (!solo || row.solo) && (row.gain ?? 1) > 0 && hasGain(c, fps);
    });
  }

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

  async function run() {
    if (rendering) return toast("Экспорт уже идёт");
    if (!project?.clips.length) return toast("Сначала добавьте клип");
    pause();
    let presets;
    try {
      presets = await request("export-presets");
    } catch (e) {
      return toast(e.message, true);
    }
    let audio;
    const range = typeof getRange === "function" ? getRange() : null;
    const dialog = toolDialog(title, `
      <div class="tool-fields">
        <label>Профиль<select name="preset">
          <option value="">Свои настройки</option>
          ${Object.keys(names).filter(k => presets[k]).map(k => `<option value="${k}">${names[k]}</option>`).join("")}
        </select></label>
        <label>Формат<select name="fmt">
          <option value="mp4">MP4 · H.264 / AAC</option>
          <option value="webm">WebM · VP9 / Opus</option>
        </select></label>
        <label>Разрешение<select name="size">
          <option value="source">Проект · ${project.width} × ${project.height}</option>
          ${["1080x1920","1920x1080","1080x1080","720x1280","1280x720","3840x2160"]
            .map(s => `<option value="${s}">${s.replace("x", " × ")}</option>`).join("")}
        </select></label>
        <label>Частота, кадр/с<select name="fps">
          ${[24,25,30,50,60].map(n => `<option value="${n}">${n}</option>`).join("")}
        </select></label>
        <label>Видео, кбит/с<input type="number" name="video_kbps" min="100" max="100000" value="8000" required></label>
        <label>Звук, кбит/с<input type="number" name="audio_kbps" min="32" max="320" value="192" required></label>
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
    field("fps").value = project.fps || 30;

    function update(event) {
      const changed = event?.target.name;
      if (changed === "preset") {
        const preset = presets[field("preset").value];
        if (preset) {
          field("fmt").value = "mp4";
          for (const key of ["size", "video_kbps", "audio_kbps"]) field(key).value = preset[key];
        }
      } else if (["size", "video_kbps", "audio_kbps", "fmt"].includes(changed)) {
        field("preset").value = "";
      }
      const fps = Number(field("fps").value);
      if (audio === undefined || changed === "fps") {
        audio = hasAudio(fps);
        field("audio_kbps").disabled = !audio;
      }
      const total = frame(length(), fps);
      const part = field("scope").value === "part";
      field("start").disabled = field("end").disabled = !part;
      const start = part ? field("start").valueAsNumber : 0;
      const end = part ? field("end").valueAsNumber : length();
      const first = frame(start, fps), stop = frame(end, fps);
      button.disabled = true;
      if (!(start >= 0 && first < stop && stop <= total)) {
        output.textContent = "Выберите хотя бы один кадр в пределах проекта.";
        return;
      }
      if (!field("video_kbps").validity.valid || (audio && !field("audio_kbps").validity.valid)) {
        output.textContent = "Введите целый битрейт видео от 100 до 100 000 и звука от 32 до 320 кбит/с.";
        return;
      }
      const options = {fps, fmt: field("fmt").value, size: field("size").value,
                       video_kbps: field("video_kbps").valueAsNumber};
      if (audio) options.audio_kbps = field("audio_kbps").valueAsNumber;
      if (part) Object.assign(options, {start: first / fps, end: stop / fps});
      const duration = (stop - first) / fps;
      const mb = (options.video_kbps + (options.audio_kbps || 0)) * duration / 8000;
      const [width, height] = options.size.split("x").map(Number);
      const reframe = options.size !== "source" && width * project.height !== height * project.width;
      const amount = mb < .1 ? `${Math.ceil(mb * 1000)} КБ` : `${mb.toFixed(1)} МБ`;
      output.textContent = `≈ ${amount} · ${stop - first} кадр. · ${duration.toFixed(3)} с` +
        (audio ? "" : " · Без звука") + ". Размер зависит от содержимого." +
        (reframe ? " Пропорции кадра изменятся, проверьте кадрирование." : "") +
        (part ? " Конечный кадр не включён. Для вырезки обрабатывается весь проект." : "");
      button.disabled = false;
      return options;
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
