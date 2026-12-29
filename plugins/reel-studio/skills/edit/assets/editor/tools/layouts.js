(() => {
  "use strict";
  async function layouts() {
    const media = assets.filter(a => a.kind === "video" || a.kind === "image");
    if (!media.length) return toast("Импортируйте видео или фото в Медиа", true);
    pause();
    const {presets} = await request("tool/layouts", {project, action: "presets"});
    const clip = current();
    const slot = clip?.layout;
    const canReplace = slot && Object.hasOwn(presets, slot.preset) && movable();
    const box = toolDialog("Разделённый экран и коллажи",
      '<form><div class="tool-fields"><label>Макет<select name="preset"></select></label>' +
      '<label data-add>Звук новых ячеек<select name="audio"></select></label>' +
      '<label data-add>Начало, с<input type="number" step="any" min="0" name="at" required></label>' +
      '<label data-add>Длительность, с<input type="number" step="any" min="0.001" name="duration" required></label></div>' +
      '<div data-preview style="position:relative;margin:12px auto;overflow:hidden;background:#151515"></div>' +
      '<div class="tool-fields" data-cells></div><p class="tool-note" role="status"></p>' +
      '<div class="tool-actions"><button class="primary" type="submit"></button></div></form>');
    const form = box.querySelector("form");
    const {preset, audio, at, duration} = form.elements;
    const preview = form.querySelector("[data-preview]");
    const cells = form.querySelector("[data-cells]");
    const status = form.querySelector("[role=status]");
    const submit = form.querySelector("button");
    const ratio = project.width/project.height;
    preview.style.width = Math.min(290, 144*ratio) + "px";
    preview.style.aspectRatio = String(ratio);
    if (canReplace) preset.add(new Option("Заменить ячейку " + slot.cell, "replace"));
    for (const [id, [label]] of Object.entries(presets)) preset.add(new Option(label, id));
    const range = typeof getRange === "function" ? getRange() : null;
    at.value = pretty(snapTime(range?.start ?? position), 6);
    duration.value = range ? pretty(range.end - range.start, 6) : 3;

    let rows = [], editedDuration = Boolean(range);
    duration.oninput = () => { editedDuration = true; };
    function updateDuration() {
      if (editedDuration || preset.value === "replace") return;
      const limits = rows.map(({source, offset}) => {
        const a = media[source.selectedIndex];
        return a.kind === "video" ? a.duration - Number(offset.value) : Infinity;
      });
      duration.value = pretty(Math.max(1/project.fps, snapTime(Math.min(3, ...limits))), 6);
    }
    function rebuild() {
      const replace = preset.value === "replace";
      const rects = replace ? [[0, 0, 1, 1]] : presets[preset.value][1];
      for (const el of form.querySelectorAll("[data-add]")) {
        el.style.display = replace ? "none" : "";
        el.querySelector("input,select").disabled = replace;
      }
      submit.textContent = replace ? "Заменить источник" : "Добавить на таймлайн";
      status.textContent = replace
        ? "Клип сохранит время и дорожку. Маска и масштаб будут пересчитаны для новой ячейки."
        : "Миниатюры показывают начало файлов. Для видео укажите смещение от начала исходника.";
      preview.style.display = replace ? "none" : "";
      cells.replaceChildren();
      preview.replaceChildren();
      audio.replaceChildren(new Option("Без звука", 0));
      const first = Math.max(0, media.findIndex(a => a.path === clip?.path));
      rows = rects.map(([x, y, w, h], i) => {
        const n = replace ? slot.cell : i+1;
        const field = document.createElement("label");
        field.textContent = "Ячейка " + n;
        const source = document.createElement("select");
        for (const a of media) source.add(new Option(a.name, a.path));
        source.selectedIndex = (first+i) % media.length;
        field.append(source);
        const timing = document.createElement("label");
        timing.innerHTML = 'Смещение, с<input type="number" required min="0" step="any" value="0">';
        const offset = timing.querySelector("input");
        cells.append(field, timing);
        const panel = document.createElement("div");
        Object.assign(panel.style, {position:"absolute", left:x*100+"%", top:y*100+"%", width:w*100+"%",
          height:h*100+"%", outline:"1px solid #fff9", outlineOffset:"-1px"});
        const thumb = document.createElement("img");
        thumb.alt = "";
        thumb.style.cssText = "width:100%;height:100%;object-fit:cover";
        const badge = document.createElement("b");
        badge.textContent = n;
        badge.style.cssText = "position:absolute;left:2px;top:2px;background:#000a;color:white;padding:2px 6px";
        panel.append(thumb, badge);
        preview.append(panel);
        const sound = new Option("Ячейка " + n, n);
        audio.add(sound);
        source.onchange = () => {
          const a = media[source.selectedIndex];
          thumb.src = a.thumb;
          offset.disabled = a.kind === "image";
          offset.value = 0;
          sound.disabled = !a.audio;
          if (sound.disabled && sound.selected) audio.value = "0";
          if (rows[i]?.source === source) updateDuration();
        };
        offset.oninput = updateDuration;
        source.onchange();
        if (replace && !offset.disabled) offset.value = clip.offset || 0;
        return {source, offset};
      });
      updateDuration();
    }
    preset.onchange = rebuild;
    rebuild();
    form.onsubmit = async event => {
      event.preventDefault();
      if (submit.disabled) return;
      const action = preset.value === "replace" ? {action:"replace", id:clip.id}
        : {action:"add", preset:preset.value, at:+at.value, duration:+duration.value, audio:+audio.value};
      const before = snapshot();
      submit.disabled = true;
      try {
        const result = await request("tool/layouts", {project, ...action, locked:[...locked],
          paths: rows.map(r => r.source.value), offsets: rows.map(r => +r.offset.value)});
        if (!box.open) return;
        if (snapshot() !== before) throw Error("Проект изменился. Откройте макеты заново.");
        edit(() => {
          const old = nodes.get(result.focus);
          if (old) { old.removeAttribute("src"); nodes.delete(result.focus); }
          project = result.project;
          selected = result.focus;
          position = current().at;
        });
        box.close();
        $("tracks").scrollTop = 0;
      } catch (error) {
        status.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    };
  }
  registerTool({id:"layouts", title:"Разделённый экран и коллажи", group:"Монтаж", run:layouts});
})();
