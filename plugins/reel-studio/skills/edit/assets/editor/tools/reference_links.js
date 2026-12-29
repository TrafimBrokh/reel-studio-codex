(() => {
  "use strict";
  const social = /https:\/\/(?:(?:www|m|vm|vt)\.)?(?:instagram\.com|tiktok\.com|youtube\.com|youtu\.be)\/[^\s<>"']+/i;
  const extract = text => text.match(social)?.[0].replace(/[.,!?)\]]+$/, "") || "";
  const rows = () => Array.isArray(project.referenceLinks) ? project.referenceLinks : [];

  function openReference(initial = "") {
    const d = toolDialog("Ссылки на референсы", `
      <p class="tool-note">Вставьте ссылку на публикацию в Instagram, TikTok или YouTube. Для анализа стиля выберите свой оригинал из медиатеки. Видео из соцсетей не скачивается.</p>
      <div class="tool-fields">
        <label style="grid-column:1/-1">Публикация<input type="url" maxlength="4096" placeholder="https://…"></label>
        <label>Видео<select><option value="">Только ссылка</option></select></label>
        <label>Заметка<input type="text" maxlength="500" placeholder="Например, ритм склеек"></label>
      </div>
      <div class="tool-actions"><button class="ref-cancel" hidden>Отменить правку</button><button class="primary">Добавить в проект</button></div>
      <p role="status" class="tool-note"></p><div class="ref-list"></div>`);
    const url = d.querySelector("input[type=url]"), path = d.querySelector("select");
    const note = d.querySelector("input[type=text]"), button = d.querySelector(".primary");
    const status = d.querySelector("[role=status]"), list = d.querySelector(".ref-list");
    for (const asset of assets.filter(a => a.kind === "video")) {
      path.add(new Option(asset.name, asset.path));
    }
    const cancel = d.querySelector(".ref-cancel");
    cancel.onclick = () => {
      url.readOnly = false;
      url.value = path.value = note.value = "";
      button.textContent = "Добавить в проект";
      cancel.hidden = true;
      status.textContent = "";
    };
    function fill(item) {
      url.readOnly = true;
      button.textContent = "Сохранить правку";
      cancel.hidden = false;
      status.textContent = "";
      url.value = item.url;
      note.value = item.note || "";
      path.value = item.path || "";
      if (path.selectedIndex < 0) {
        path.value = "";
        status.textContent = "Видео недоступно. Импортируйте оригинал заново или сохраните только ссылку.";
      }
      url.focus();
    }
    function draw() {
      list.replaceChildren();
      rows().forEach((item, index) => {
        if (!item || typeof item.url !== "string") return;
        const row = document.createElement("section"), actions = document.createElement("div");
        row.style.cssText = "border-top:1px solid var(--border);padding:10px 0;overflow-wrap:anywhere";
        actions.className = "tool-actions";
        const text = document.createElement("p");
        text.textContent = [item.note, assets.find(a=>a.path===item.path)?.name || item.path].filter(Boolean).join(" · ");
        const link = document.createElement("a");
        link.textContent = item.url;
        link.style.color = "inherit";
        if (extract(item.url) === item.url && item.url && !item.url.includes("\\")) {
          link.href = item.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
        }
        const update = document.createElement("button"), remove = document.createElement("button");
        update.textContent = "Изменить";
        update.onclick = () => fill(item);
        remove.textContent = "Удалить ссылку";
        remove.onclick = () => {
          edit(() => { project.referenceLinks = rows().filter((_, i) => i !== index); });
          cancel.click();
          draw();
          status.textContent = "Ссылка удалена. Исходный файл сохранён.";
        };
        actions.append(update, remove);
        row.append(link, text, actions);
        list.prepend(row);
      });
    }
    url.value = initial;
    button.onclick = async () => {
      button.disabled = true;
      const before = snapshot();
      try {
        const result = await request("tool/reference_links", {project, url:url.value.trim(),
          path:path.value || null, note:note.value, replace:url.readOnly});
        if (!d.open) return;
        if (before !== snapshot()) throw Error("Проект изменился. Повторите добавление.");
        edit(() => { project.referenceLinks = result.referenceLinks; });
        cancel.click();
        status.textContent = "Ссылка добавлена. Сохраните проект, чтобы вернуться к ней позже.";
        draw();
      } catch (error) {
        status.textContent = error.message;
      } finally { button.disabled = false; }
    };
    draw();
    url.focus();
  }

  document.addEventListener("reel:chat-open", ({detail:{dialog, prompt, busy}}) => {
    const ideas = dialog.querySelector(".chatIdeas");
    if (!ideas) return;
    const add = document.createElement("button");
    add.textContent = "Сохранить референс";
    const sync = () => { add.hidden = !extract(prompt.value); };
    prompt.addEventListener("input", sync);
    add.onclick = () => {
      const link = extract(prompt.value);
      if (link && !busy()) openReference(link);
    };
    ideas.prepend(add);
    sync();
  });
  registerTool({id:"reference-links", title:"Ссылки на референсы", group:"Проект", run:openReference});
})();
