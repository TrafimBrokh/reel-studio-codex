(() => {
  "use strict";
  const title = "Аккаунты";
  const providers = {instagram:"Instagram", youtube:"YouTube", tiktok:"TikTok", drive:"Google Drive", dropbox:"Dropbox"};
  const labels = {
    comments:"Читать комментарии", replies:"Читать ветку", reply:"Ответить публично",
    hide:"Скрывать", show:"Восстанавливать", moderate:"Модерировать",
    inbox:"Список чатов Direct", messages:"Читать личные сообщения", direct_reply:"Ответить в Direct",
    insights:"Статистика", ideas:"Идеи из статистики", publish:"Публикация", status:"Статус публикации",
    draft:"Черновик", profile:"Данные автора", list:"Список файлов", import:"Скачать", upload:"Загрузить",
    media:"ID публикации", video:"ID видео", comment:"ID комментария", conversation:"ID чата",
    inbound:"ID последнего входящего", recipient:"ID получателя", text:"Текст ответа", folder:"Папка"
  };
  const make = (tag, text) => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };

  async function run() {
    const state = await request("tool/accounts", {project, action:"list"});
    const d = toolDialog(title, [
      '<fieldset style="border:0;padding:0;margin:0;min-width:0">',
      '<div class="tool-fields"><label>Сервис<select data-service></select></label>',
      '<label>Профиль<select data-profile></select></label></div>',
      '<div data-settings><div class="tool-fields" style="margin-top:14px">',
      '<label>Имя профиля<input data-name placeholder="WORK" maxlength="24" autocomplete="off"></label>',
      '<label>Источник ключей<select data-source><option value="env">Окружение</option>',
      '<option value="keychain">Связка ключей macOS</option></select></label>',
      '<label><span data-id-label></span><input data-account autocomplete="off"></label></div>',
      '<p class="tool-note">Разрешить действия для этого профиля</p>',
      '<div data-rights style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px"></div>',
      '<p class="tool-note" data-keys style="overflow-wrap:anywhere;user-select:text;-webkit-user-select:text"></p>',
      '<div class="tool-actions"><button data-remove>Удалить профиль</button>',
      '<button data-check>Проверить ключи локально</button><button data-use>Выбрать</button><button data-save class="primary">Сохранить и выбрать</button></div></div>',
      '<section data-panel hidden><hr><div class="tool-fields"><label>Действие<select data-op></select></label></div>',
      '<p class="tool-note" data-tip></p><div data-fields class="tool-fields"></div>',
      '<div class="tool-actions"><button class="secondary" data-prepare></button></div>',
      '<div data-results style="overflow-wrap:anywhere;user-select:text;-webkit-user-select:text"></div>',
      '<section data-review hidden><h3>Проверьте перед отправкой</h3>',
      '<p class="tool-note" style="overflow-wrap:anywhere"></p><textarea readonly aria-label="Ответ к отправке"></textarea>',
      '<div class="tool-actions"><button data-send class="primary"></button></div></section></section>',
      '</fieldset><p role="status" class="tool-note"></p>'
    ].join(""));
    const get = key => d.querySelector("[data-" + key + "]");
    const service = get("service"), profiles = get("profile"), name = get("name"), source = get("source");
    const account = get("account"), rights = get("rights"), op = get("op"), results = get("results");
    const status = d.querySelector('[role="status"]'), controls = d.querySelector("fieldset");
    const meta = () => state.catalog[service.value];
    const allowed = () => Array.from(rights.querySelectorAll("input:checked"), x => x.value);
    const alias = () => name.value.trim().toUpperCase();
    const isReply = () => ["reply", "direct_reply"].includes(op.value);
    const fields = () => Object.fromEntries(Array.from(get("fields").querySelectorAll("input,textarea"), el=>[el.name,el.value]));
    const clearReview = () => {get("review").hidden = true; get("send").onclick = null;};
    let current;

    async function perform(data, apply) {
      if (controls.disabled) return;
      controls.disabled = true;
      status.textContent = data.action === "read" ? "Запрос к сервису…" : data.action === "send" ? "Отправляем…" : "Проверяем…";
      try {
        const response = await request("tool/accounts", {project, revision:state.revision, service:service.value, ...data});
        status.textContent = "";
        if (d.open) apply(response);
      } catch (error) {
        status.textContent = error.message;
      } finally {
        controls.disabled = false;
      }
    }

    function operation(fill = {}) {
      status.textContent = "";
      clearReview();
      results.replaceChildren();
      get("fields").replaceChildren();
      if (!op.value) return;
      for (const key of meta().fields[op.value]) {
        const label = make("label", labels[key]);
        const input = document.createElement(key === "text" ? "textarea" : "input");
        if (key === "text") label.style.gridColumn = "1 / -1";
        if (key === "folder") input.placeholder = service.value === "drive" ? "ID или root" : "/Папка";
        input.autocomplete = "off";
        input.value = fill[key] || "";
        input.name = key;
        input.oninput = () => {clearReview(); results.replaceChildren(); status.textContent = "";};
        label.append(input);
        get("fields").append(label);
      }
      get("tip").textContent = isReply()
        ? "Проверьте профиль и ID. Предпросмотр выполняется локально."
        : "Запрос к сервису по нажатию. Будет показана первая страница." +
          (op.value === "messages" ? " Здесь появятся имена и текст личных сообщений." : "");
      get("prepare").textContent = isReply() ? "Проверить ответ" : "Получить из " + providers[service.value];
    }

    function settingsChanged() {
      get("panel").hidden = true;
      get("check").hidden = get("use").hidden = true;
      clearReview();
      status.textContent = "";
      const prefix = source.value === "keychain" ? "Связка ключей · сервис " + state.keychain + ", имена записей" : "Переменные окружения";
      const names = new Set(allowed().map(key => meta().slots[key] + (alias() === "DEFAULT" ? "" : "_" + (alias() || "ИМЯ"))));
      get("keys").textContent = "Введите только имя профиля (A–Z, 0–9, _). Токены задайте отдельно. " +
        "Сохранение не проверяет доступ к сервису.\n" + (names.size ? prefix + "\n" + [...names].join("\n") : "Все действия запрещены.") +
        (service.value === "instagram" ? "\nВерсия API берётся из REEL_META_VERSION." : "");
    }

    function show() {
      current = state.profiles.find(p => p.service === service.value && p.name === profiles.value);
      name.readOnly = !!current;
      name.value = current?.name || "";
      source.value = current?.source || "env";
      account.value = current?.account || "";
      account.parentElement.hidden = !["instagram", "tiktok"].includes(service.value);
      get("id-label").textContent = service.value === "instagram" ? "Instagram user ID" : "TikTok Business open_id";
      rights.replaceChildren();
      op.replaceChildren();
      for (const key of Object.keys(meta().slots)) {
        const label = make("label", "");
        const input = document.createElement("input");
        input.type = "checkbox";
        input.value = key;
        input.checked = !!current?.allow.includes(key);
        label.append(input, " " + labels[key] + (meta().fields[key] ? "" : " · CLI"));
        rights.append(label);
        if (input.checked && meta().fields[key]) op.add(new Option(labels[key], key));
      }
      get("remove").hidden = !current;
      settingsChanged();
      const active = current && current.name === state.active[service.value];
      get("use").hidden = !current || active;
      get("check").hidden = !active || !current.allow.length;
      get("panel").hidden = !active || !op.value;
      operation();
    }

    function refresh(next) {
      Object.assign(state, next);
      profiles.replaceChildren();
      const active = state.active[service.value];
      for (const p of state.profiles.filter(p=>p.service === service.value))
        profiles.add(new Option(p.name + (p.name === active ? " · активный" : ""), p.name));
      profiles.add(new Option("+ Новый профиль", ""));
      profiles.value = active || "";
      show();
    }

    function rows(data) {
      if (!data.rows.length) status.textContent = "Нет записей на этой странице.";
      for (const row of data.rows) {
        const line = make("p", row.label);
        const body = make("p", row.text);
        body.className = "tool-note";
        results.append(line, body);
        if (!row.fill || !Object.keys(row.fill).length) continue;
        const next = {comments:"reply", inbox:"messages", messages:"direct_reply"}[op.value];
        if (!next || !current.allow.includes(next)) continue;
        const use = make("button", labels[next]);
        use.className = "secondary";
        use.onclick = () => {
          const values = {...fields(), ...row.fill};
          op.value = next;
          operation(values);
          get("fields").querySelector("textarea,input")?.focus();
        };
        results.append(use);
      }
    }

    function review(data) {
      const area = get("review");
      const target = Object.entries(data.fields).filter(([key])=>key !== "text").map(([key,v])=>labels[key] + " · " + v);
      area.querySelector("p").textContent = [providers[service.value], data.profile.name, data.profile.account,
        labels[data.op]].filter(Boolean).join(" · ") + "\n" + target.join("\n");
      area.querySelector("textarea").value = data.fields.text;
      area.hidden = false;
      const send = get("send");
      send.textContent = op.value === "direct_reply" ? "Подтвердить и отправить в Direct" : "Подтвердить публичный ответ";
      send.onclick = () => {
        clearReview();
        perform({action:"send", review:data.review, confirm:true, name:current.name, op:op.value, fields:fields()}, result => {
          operation();
          status.textContent = "Сервис принял ответ · " + result.accepted + ". Доставка не проверена.";
        });
      };
      area.scrollIntoView({block:"nearest"});
    }

    service.onchange = () => refresh({});
    profiles.onchange = show;
    get("settings").oninput = settingsChanged;
    op.onchange = () => operation();
    get("prepare").onclick = () => {
      clearReview();
      results.replaceChildren();
      perform({action:isReply() ? "preview" : "read", name:current.name, op:op.value, fields:fields()}, isReply() ? review : rows);
    };
    get("save").onclick = () => {
      if (!current && state.profiles.some(p=>p.service === service.value && p.name === alias())) {
        status.textContent = "Профиль уже существует. Выберите его в списке.";
        return;
      }
      perform({action:"save", name:alias(), source:source.value, account:account.value.trim(), allow:allowed()}, refresh);
    };
    get("check").onclick = () => {
      clearReview();
      perform({action:"check", name:current.name}, result => {
        status.textContent = Object.entries(result.available).map(([key, ok]) =>
          key + (ok ? " · доступен" : " · недоступен")).join("\n") + "\nПрава в сервисе не проверялись.";
      });
    };
    get("use").onclick = () => perform({action:"use", name:current.name}, refresh);
    get("remove").onclick = () => {
      if (window.confirm("Удалить локальный профиль " + current.name + "? Ключи останутся у вас."))
        perform({action:"remove", name:current.name}, refresh);
    };
    for (const key of Object.keys(state.catalog)) service.add(new Option(providers[key], key));
    refresh({});
  }

  registerTool({id:"accounts", title, group:"Проект", run});
})();
