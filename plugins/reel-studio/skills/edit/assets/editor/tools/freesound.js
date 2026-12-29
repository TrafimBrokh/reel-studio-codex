(() => {
  "use strict";
  const title = "Эффекты Freesound";

  function run() {
    const box = toolDialog(title, `
      <p class="tool-note">Freesound получит текст запроса. Для поиска нужен ключ FREESOUND_API_KEY.
      Только звуковые эффекты до 10 с с лицензией CC0. Для коммерческого использования проверьте условия API.</p>
      <form class="tool-actions">
        <input style="flex:1;min-width:120px" aria-label="Звуковой эффект" placeholder="Например, door slam" maxlength="120" required>
        <button class="primary">Найти</button>
      </form>
      <p class="tool-note" role="status"></p>
      <section hidden>
        <select aria-label="Результаты Freesound" style="width:100%"></select>
        <p><a class="tool-note" target="_blank" rel="noopener noreferrer"></a></p>
        <label><input type="checkbox"> Я проверил источник. Это эффект без музыки.</label>
        <div class="tool-actions"><button data-preview disabled>Загрузить превью</button></div>
        <audio controls hidden style="width:100%"></audio>
        <div class="tool-actions"><button data-add disabled class="primary">Добавить WAV в медиа</button></div>
      </section>
      <div class="tool-actions"><button data-more hidden>Следующая страница</button></div>`);
    const get = selector => box.querySelector(selector);
    const form = get("form"), input = get("form input"), status = get('[role="status"]');
    const section = get("section"), select = get("select"), link = get("section a");
    const audio = get("audio"), confirm = get('input[type="checkbox"]');
    const preview = get("[data-preview]"), add = get("[data-add]"), more = get("[data-more]");
    let page = 1, results = [], src = "", busy = false;

    function reset() {
      audio.pause();
      audio.removeAttribute("src");
      audio.hidden = true;
      src = "";
      confirm.checked = false;
      preview.disabled = add.disabled = true;
    }

    function show(item) {
      link.href = item.source;
      link.textContent = item.credit;
    }

    async function perform(data, apply) {
      if (busy) return;
      busy = true;
      status.textContent = data.action === "import" ? "Сохраняем WAV…" : "Запрос к Freesound…";
      input.disabled = get("form button").disabled = more.disabled = select.disabled =
        confirm.disabled = preview.disabled = add.disabled = true;
      try {
        const response = await request("tool/freesound", {project, ...data});
        status.textContent = "";
        if (box.open || data.action === "import") apply(response);
      } catch (error) {
        status.textContent = error.message;
      } finally {
        busy = false;
        input.disabled = get("form button").disabled = more.disabled = select.disabled = confirm.disabled = false;
        preview.disabled = !confirm.checked;
        add.disabled = !src || !confirm.checked;
      }
    }

    function search(nextPage) {
      reset();
      section.hidden = more.hidden = true;
      return perform({action:"search", query:input.value, page:nextPage}, response => {
        results = response.results;
        page = response.page;
        more.hidden = !response.more;
        select.replaceChildren();
        for (const item of results)
          select.add(new Option(item.name + " · " + item.duration.toFixed(2) + " с · " + item.creator, item.id));
        section.hidden = !results.length;
        if (results.length) show(results[0]);
        else status.textContent = "На этой странице нет подходящих эффектов.";
      });
    }
    form.onsubmit = event => {event.preventDefault(); return search(1);};
    input.oninput = () => {reset(); status.textContent = ""; section.hidden = more.hidden = true;};
    more.onclick = () => search(page + 1);
    select.onchange = () => {reset(); status.textContent = ""; show(results[select.selectedIndex]);};
    confirm.onchange = () => {
      preview.disabled = !confirm.checked;
      add.disabled = !src || !confirm.checked;
    };
    preview.onclick = () => perform({action:"preview", id:Number(select.value), confirm_sfx:confirm.checked}, response => {
      show(response.info);
      audio.src = src = response.src;
      audio.hidden = false;
      status.textContent = "Прослушайте локальное превью перед импортом. Сведения об авторе сохранятся рядом с WAV.";
    });
    add.onclick = () => perform({action:"import", src}, response => {
      assets.push(response.asset);
      $("filesTab").click();
      box.close();
      toast("Добавлено в медиа · " + response.asset.name);
    });
    box.addEventListener("close", reset);
    input.focus();
  }

  registerTool({id:"freesound", title, group:"Звук", run});
})();
