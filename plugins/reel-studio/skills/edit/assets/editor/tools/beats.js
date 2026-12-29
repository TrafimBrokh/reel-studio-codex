(() => {
  "use strict";
  const names = {verse:"Куплет", chorus:"Припев", steady:"Ровный ритм", drop:"Дроп", repeat:"Повтор"};
  function beats() {
    const music = project.clips.filter(c => c.kind === "audio" && c.role !== "voice" && (c.speed ?? 1) === 1);
    const media = assets.filter(a => a.kind === "video" || a.kind === "image");
    if (!music.length || !media.length)
      return toast("Положите аудиоклип на таймлайн и импортируйте видео или фото", true);
    const box = toolDialog("Монтаж по частям трека", `
      <form><div class="tool-fields">
        <label>Аудиоклип<select name="music"></select></label>
        <label>Долей в такте<select name="meter"><option>2</option><option>3</option>
          <option selected>4</option><option>6</option></select></label>
        <label style="grid-column:1/-1">Как менять планы
          <textarea name="prompt" rows="3" maxlength="1000">В припеве по каждой доле, в куплете реже, закончить на последнем акценте</textarea>
        </label>
      </div>
      <p class="tool-note">Можно написать «куплет каждые 2 доли, припев по тактам, удержать дроп». Границы приблизительные. Конец по акценту укоротит выбранный звук и новые планы. Остальные клипы, включая речь, останутся на месте.</p>
      <details open><summary>Видео и фото для нового слоя без звука</summary>
        <div data-media style="display:grid;gap:6px;max-height:140px;overflow:auto;margin:10px 0"></div>
      </details>
      <label><input type="checkbox" name="reuse"> Повторять видео, если материал закончится</label>
      <p class="tool-note" role="status" aria-live="polite" style="max-height:180px;overflow:auto"></p>
      <div class="tool-actions"><button type="submit">Рассчитать</button>
        <button type="button" class="primary" data-apply disabled>Применить</button></div></form>`);
    const form = box.querySelector("form");
    const {music: source, meter, prompt, reuse} = form.elements;
    const status = form.querySelector("[role=status]");
    const preview = form.querySelector("[type=submit]");
    const apply = form.querySelector("[data-apply]");
    for (const clip of music)
      source.add(new Option(title(clip) + " · " + clock(clip.at), clip.id, false, current() === clip));
    const checks = media.map(asset => {
      const row = document.createElement("label");
      const check = document.createElement("input");
      check.type = "checkbox";
      check.checked = true;
      row.append(check, " " + asset.name);
      form.querySelector("[data-media]").append(row);
      return check;
    });
    let result, before;
    form.oninput = () => { apply.disabled = true; status.textContent = ""; };
    form.onsubmit = async event => {
      event.preventDefault();
      if (preview.disabled) return;
      before = snapshot();
      const paths = media.filter((_, i) => checks[i].checked).map(a => a.path);
      for (const field of form.elements) field.disabled = true;
      status.textContent = "Ищем акценты…";
      try {
        result = await request("tool/beats", {project, paths, id:source.value, meter:+meter.value,
          prompt:prompt.value, reuse:reuse.checked, locked:[...locked]});
        if (!box.open) return;
        const report = result.project.beatSync;
        const lines = [report.pulses.length + " акц. · " + report.cutFrames.length + " скл. · конец " +
          clock(report.at + report.endFrame/project.fps) + (result.trimmed ? " · звук будет укорочен" : "")];
        if (report.unmatched.length)
          lines.push("Не найдены разделы — " + report.unmatched.map(t => names[t]).join(", "));
        for (const s of report.sections) {
          const label = names[s.kind] + (s.drop ? " · дроп" : "") + (s.repeatOf ? " · повтор №" + s.repeatOf : "");
          lines.push(clock(report.at+s.start) + "  " + label + " — " + (s.stride ? "шаг " + s.stride : "один план"));
        }
        status.textContent = lines.join("\n");
        apply.disabled = false;
      } catch (error) {
        status.textContent = error.message;
      } finally {
        for (const field of form.elements) if (field !== apply) field.disabled = false;
      }
    };
    apply.onclick = () => {
      if (before !== snapshot() || locked.has(result.track)) {
        status.textContent = "Монтаж изменился. Повторите расчёт.";
        return;
      }
      edit(() => {
        project = result.project;
        selected = result.focus;
        position = current().at;
      });
      box.close();
    };
  }
  registerTool({id:"beats", title:"Монтаж по частям трека", group:"Монтаж", run:beats});
})();
