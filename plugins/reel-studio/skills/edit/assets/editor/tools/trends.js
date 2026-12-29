(() => {
  "use strict";
  // This consent lives only in the current editor tab, never in a project.
  let automatic = false, language = "ru", selected = "all";
  const loadedCharts = new Set();
  let peerAuto = false, source = "tilvids.com", duration = 180;
  const labels = {views:"просмотров", likes:"отметок «Нравится»", engagement:"лайков и комментариев"};
  const number = n => Number(n).toLocaleString("ru-RU");
  function run() {
    const d = toolDialog("Лента трендов и идей", `
      <div class="tool-fields">
        <label>Ниша<select data-niche><option value="all">Все темы</option></select></label>
        <label>Показатель роликов<select data-metric>
          <option value="views">Просмотры</option><option value="likes">Лайки</option>
          <option value="engagement">Лайки и комментарии</option></select></label>
      </div>
      <p><label>Приоритетные слова и авторы<input data-terms maxlength="512" placeholder="кофе #travel @studio"></label></p>
      <div class="tool-actions"><button data-prefer class="primary">Сохранить интересы</button>
        <button data-undo hidden>Отменить оценку</button></div>
      <p class="tool-note" role="status"></p>
      <h3>Короткие видео в трендах PeerTube</h3>
      <div class="tool-fields">
        <label>Сервер<select data-instance><option>tilvids.com</option><option>framatube.org</option></select></label>
        <label>Длительность<select data-duration>
          <option value="60">До минуты</option><option value="90">До 90 секунд</option>
          <option value="180">До трёх минут</option></select></label>
      </div>
      <div class="tool-actions"><button data-peer class="secondary">Загрузить без ключа</button></div>
      <p class="tool-note"><label><input data-peer-auto type="checkbox"> При открытии обновлять раз в 6 часов в этой вкладке</label>
      Запрашивается список на выбранном сервере. Ниша и длительность фильтруются здесь. Открытие ссылки ведёт на сайт автора или площадки.</p>
      <p data-peer-status class="tool-note" role="status"></p>
      <div data-shorts></div>
      <details>
        <summary>Добавить ролики Instagram и TikTok</summary>
        <p class="tool-note">Выберите разрешённый экспорт для этой базы проекта. CSV или JSON до 2 МБ. Метрики и описания останутся на этом устройстве.</p>
        <input data-file type="file" accept=".csv,.json" aria-label="Экспорт роликов">
        <div class="tool-actions"><button data-dataset>Загрузить с настроенного HTTPS-источника</button></div>
      </details>
      <div data-posts></div>
      <h3>Популярные статьи Википедии</h3>
      <div class="tool-fields"><label>Язык<select data-lang>
        <option>ru</option><option>en</option><option>uk</option><option>de</option>
        <option>fr</option><option>es</option><option>it</option><option>pt</option><option>pl</option>
      </select></label><button data-wiki class="secondary">Загрузить из Wikimedia</button></div>
      <p class="tool-note"><label><input data-auto type="checkbox"> Обновлять при открытии ленты в этой вкладке раз в 6 часов</label>
      Запрос передаёт Wikimedia язык и дату. Интересы и проект остаются на устройстве.</p>
      <div data-topics></div>
      <details>
        <summary>Чарт YouTube</summary>
        <p class="tool-note">Используется ключ YOUTUBE_API_KEY и квота вашего проекта Google. В чарте есть и длинные видео.</p>
        <div class="tool-fields">
          <label>Код страны<input data-region maxlength="2" value="US"></label>
          <label>Категория · 0 для всех<input data-category value="0" maxlength="4"></label>
        </div>
        <div class="tool-actions"><button data-youtube class="secondary">Запросить чарт YouTube</button></div>
        <div data-chart></div>
      </details>
      <h3>Идеи для съёмки</h3>
      <p class="tool-note">Авторские подсказки без статистики популярности</p>
      <div data-ideas></div>`);
    const get = name => d.querySelector("[data-" + name + "]");
    const status = d.querySelector("[role=status]");
    const undo = get("undo");
    let lastVote;
    get("auto").checked = automatic;
    get("lang").value = language;
    function element(host, tag, text, cls = "") {
      const node = document.createElement(tag);
      node.textContent = text;
      node.className = cls;
      host.append(node);
      return node;
    }
    function card(host, title, caption, url) {
      const block = element(host, "article", "");
      block.style.cssText = "border-top:1px solid var(--line);padding:10px 0;overflow-wrap:anywhere;user-select:text;-webkit-user-select:text";
      const link = /^https:\/\/(?:[a-z]{2}\.wikipedia\.org|www\.(?:youtube|tiktok|instagram)\.com|tilvids\.com|framatube\.org)\//.test(url);
      const head = element(block, link ? "a" : "strong", title);
      if (link) {
        head.href = url;
        head.rel = "noopener noreferrer";
        head.target = "_blank";
        head.style.color = "var(--accent)";
      }
      element(block, "p", caption, "tool-note");
      return block;
    }
    get("instance").value = source;
    get("duration").value = String(duration);
    get("peer-auto").checked = peerAuto;
    let generation = 0;
    async function peer(mode) {
      const current = ++generation;
      const info = get("peer-status"), list = get("shorts");
      list.replaceChildren();
      info.textContent = "";
      if (mode === "read" && !loadedCharts.has(source)) { get("peer").disabled = false; return; }
      info.textContent = "Загрузка списка…";
      get("peer").disabled = true;
      try {
        const data = await request("tool/peertube",{project,mode,source,duration,niche:selected});
        if (!d.open || current !== generation) return;
        if (!data.updated_utc) { info.textContent = "Загрузите список заново."; return; }
        loadedCharts.add(data.source);
        info.textContent = [data.warning, data.source, data.updated_utc.slice(0,16).replace("T"," ") + " UTC"].filter(Boolean).join(" · ");
        if (!data.videos.length) element(list,"p","Нет совпадений среди первых 100 видео. Измените нишу, длительность или сервер.", "tool-note");
        for (const row of data.videos) {
          const caption = [row.channel,row.seconds + " с",number(row.views) + " просмотров",row.published_utc.slice(0,10),row.licence].join(" · ");
          card(list,row.title,caption,row.url);
        }
      } catch {
        if (current === generation) info.textContent = "Не удалось получить список PeerTube. Попробуйте позже.";
      } finally {
        if (current === generation) get("peer").disabled = false;
      }
    }
    get("peer").onclick = () => peer("refresh");
    get("instance").onchange = e => {
      source = e.target.value;
      get("peer-auto").checked = peerAuto = false;
      get("peer").disabled = false;
      return peer("read");
    };
    get("duration").onchange = e => { duration = Number(e.target.value); return peer("read"); };
    get("peer-auto").onchange = e => { peerAuto = e.target.checked; if (peerAuto) return peer("auto"); };
    function render(data) {
      const niche = get("niche");
      if (niche.options.length === 1) {
        for (const [id,label] of Object.entries(data.niches)) niche.add(new Option(label,id));
      }
      niche.value = selected = data.niche;
      get("terms").value = data.interests.join(" ");
      const posts = get("posts"), ideas = get("ideas"), topics = get("topics");
      posts.replaceChildren();
      topics.replaceChildren();
      ideas.replaceChildren();
      element(posts, "h3", "Мои источники · 30 дней");
      if (!data.recommendations.length) element(posts, "p", "Нет подходящих роликов. Добавьте экспорт или смените нишу и показатель.", "tool-note");
      for (const item of data.recommendations) {
        const name = item.platform === "tiktok" ? "TikTok" : "Instagram";
        const estimate = item.low_confidence ? "Недостаточно данных для сравнения" : item.breakout + "× к медиане автора";
        const block = card(posts, name + " · @" + item.handle, item.caption.slice(0,200), item.url);
        element(block, "p", number(item.value) + " " + labels[item.metric] + " · " + item.observed_utc.slice(0,10) + " · " + estimate);
        for (const [key,label] of [["like","Больше похожих"],["hide","Скрыть"]]) {
          element(block,"button",label).onclick = () => update("vote",{code:item.shortcode,vote:key});
        }
      }
      if (!data.public.length) {
        element(topics,"p",data.wiki_updated ? "В этой нише нет совпадений по заголовкам." : "Загрузите темы без регистрации и ключа.", "tool-note");
      }
      for (const item of data.public) {
        card(topics,item.title,"№ " + item.rank + " · " + number(item.views) + " просмотров статьи · " + item.date,item.url);
      }
      for (const item of data.ideas) {
        const block = card(ideas,item.label + " · " + item.title,item.prompt);
        element(block,"button","Скопировать идею").onclick = async () => {
          try {
            await navigator.clipboard.writeText(item.title + "\n" + item.prompt);
            status.textContent = "Идея скопирована";
          } catch { status.textContent = "Выделите и скопируйте текст вручную"; }
        };
      }
    }
    async function update(action, extra = {}) {
      status.textContent = "Обновление…";
      const controls = d.querySelectorAll(".tool-body button, input, select");
      controls.forEach(n => n.disabled = true);
      try {
        const data = await request("tool/trends", {project, action, niche:selected, lang:language, metric:get("metric").value, ...extra});
        if (!d.open) return;
        status.textContent = data.warning || "";
        if (action === "youtube") {
          const chart = get("chart");
          chart.replaceChildren();
          if (!data.videos.length) element(chart,"p","Нет видео для выбранной страны и категории.");
          for (const item of data.videos) {
            card(chart,item.title,"YouTube · " + (item.channel || "") + (item.views == null ? "" : " · " + number(item.views) + " просмотров"),item.url);
          }
          return;
        }
        render(data);
        if (action === "vote") {
          lastVote = extra.vote === "clear" ? null : extra.code;
          undo.hidden = !lastVote;
        }
        if (data.imported) {
          const skipped = Object.values(data.imported.skipped).reduce((a,b) => a+b,0);
          status.textContent = "Добавлено наблюдений · " + data.imported.added_snapshots + " · Пропущено строк · " + skipped;
        }
      } catch (error) {
        status.textContent = error.message;
      } finally {
        controls.forEach(n => n.disabled = false);
      }
    }
    undo.onclick = () => update("vote",{code:lastVote,vote:"clear"});
    get("niche").onchange = async e => {
      selected = e.target.value;
      await update("read");
      if (d.open) await peer("read");
    };
    get("lang").onchange = e => { language = e.target.value; return update(automatic ? "auto" : "read"); };
    get("metric").onchange = () => update("read");
    get("prefer").onclick = () => update("prefer", {terms:get("terms").value});
    get("wiki").onclick = () => update("wiki");
    get("auto").onchange = e => { automatic = e.target.checked; if (automatic) return update("auto"); };
    get("dataset").onclick = () => update("dataset");
    get("youtube").onclick = () => update("youtube",{region:get("region").value.toUpperCase(),category:get("category").value});
    get("file").onchange = async e => {
      const file = e.target.files[0];
      if (!file) return;
      e.target.value = "";
      if (file.size > 2 * 1024**2) { status.textContent = "Выберите файл до 2 МБ"; return; }
      try {
        const text = await file.text();
        if (d.open) await update("import",{text,csv:/\.csv$/i.test(file.name),observed:file.lastModified/1000});
      } catch { status.textContent = "Не удалось прочитать файл"; }
    };
    return update(automatic ? "auto" : "read").then(() => {
      if (d.open) return peer(peerAuto ? "auto" : "read");
    });
  }
  registerTool({id:"trends",title:"Лента трендов и идей",group:"Проект",run});
})();
