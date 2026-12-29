(() => {
  "use strict";
  let activeKey = "", lastNotice = "", queued = Promise.resolve();
  const api = (action, key, extra={}) => request("tool/sync", {action, project, key, ...extra});
  const warnings = result => (result.warnings || []).join(" ");
  function activate(key) {
    activeKey = key;
    lastNotice = "";
  }
  window.addEventListener("reel:saved", event => {
    const key = activeKey;
    if (!key) return;
    const json = event.detail;
    queued = queued.then(async () => {
      if (key !== activeKey || json !== saved) return;
      const state = await api("push", key, {project: JSON.parse(json)});
      const message = state.incoming ? "Есть конфликт версий. Откройте синхронизацию." :
        "Проект записан в общую папку.";
      toast(message + " " + warnings(state), state.incoming || !!warnings(state));
    }).catch(error => toast("Сохранено локально. " + error.message, true));
  });
  setInterval(async () => {
    if (!activeKey || document.hidden || saving) return;
    try {
      const key = activeKey;
      const state = await api("status", key);
      const mark = JSON.stringify(state.heads);
      if (key === activeKey && state.incoming && lastNotice !== mark) {
        lastNotice = mark;
        toast("В общей папке есть изменения. Откройте синхронизацию.", true);
      }
    } catch (error) {
      if (lastNotice !== error.message) toast(error.message, true);
      lastNotice = error.message;
    }
  }, 45000);

  async function openSync() {
    await queued;
    const config = await api("config");
    if (!config.enabled) {
      toolDialog("Синхронизация проекта", `<p class="tool-note">Запустите редактор с переменной
        REEL_STUDIO_SYNC_DIR. Укажите полный путь к своей папке iCloud Drive или Dropbox на каждом Mac.
        До подключения проект останется на этом компьютере.</p>`);
      return;
    }
    const d = toolDialog("Синхронизация проекта", `
      <p class="tool-note">В общую папку попадут монтаж, все версии и полные исходники, включая
        импорты, вырезанные фрагменты и LUT. Передавайте только разрешённые материалы.
        Для получения другого проекта откройте пустой монтаж.</p>
      <div class="tool-fields">
        <label>Общий проект<select data-project></select></label>
        <label>Код проекта<input maxlength="48" placeholder="summer-01" autocomplete="off"></label>
      </div>
      <label>Версия<select data-version></select></label>
      <p class="tool-note" role="status"></p>
      <label><input type="checkbox"> При сохранении в этой вкладке отправлять изменения и проверять обновления</label>
      <div class="tool-actions"><button>Обновить</button><button>Получить версию</button>
        <button class="primary">Отправить</button></div>`);
    const [remote, versions] = d.querySelectorAll("select");
    const [field, auto] = d.querySelectorAll("input");
    const [reload, pull, push] = d.querySelectorAll(".tool-actions button");
    const note = d.querySelector("[role=status]");
    let state, busy = false;
    function projects(list) {
      remote.replaceChildren(new Option("Новый проект", ""), ...list.map(k => new Option(k,k)));
      remote.value = field.value;
      remote.disabled = field.disabled = !!config.linked;
    }
    field.value = config.linked || "";
    projects(config.keys);
    auto.checked = !!activeKey || !config.linked;
    auto.onchange = () => {
      activate(auto.checked && config.linked ? config.linked : "");
      note.textContent = activeKey ? "Автосинхронизация включена в этой вкладке." :
        auto.checked ? "Включится после отправки или получения." : "Автосинхронизация выключена.";
    };
    function controls() {
      const valid = state && state.key === field.value;
      push.disabled = busy || !valid || state.incoming;
      pull.disabled = busy || !valid || !versions.value;
      reload.disabled = d.querySelector(".dismiss").disabled = busy;
      field.disabled = remote.disabled = busy || !!config.linked;
      versions.disabled = auto.disabled = busy;
    }
    d.oncancel = e => { if (busy) e.preventDefault(); };
    async function perform(task) {
      if (busy) return;
      busy = true;
      controls();
      note.textContent = "Проверка файлов…";
      try { await task(); }
      catch (error) { note.textContent = error.message; }
      finally { busy = false; controls(); }
    }
    function show(result) {
      state = result;
      versions.replaceChildren(...state.history.map(row =>
        new Option((row.head ? "● " : "") + new Date(row.created).toLocaleString("ru") +
          " · " + row.name + " · " + row.id.slice(0,8), row.id)));
      if (state.conflict) versions.selectedIndex = -1;
      note.textContent = state.conflict ? "Параллельные версии отмечены точкой. Выберите нужную и получите её. Затем отправьте результат." :
        state.incoming ? "Доступна версия из общей папки." :
        state.linked ? "Проект подключён. Можно отправить местные изменения или восстановить версию." :
        "Отправьте сохранённый проект, чтобы подключить эту папку.";
    }
    function refresh() {
      return perform(async () => {
        state = null;
        versions.replaceChildren();
        const key = field.value;
        projects((await api("config")).keys);
        if (!key) {
          note.textContent = "Выберите проект или задайте новый код из букв a–z, цифр, _ и -.";
          return;
        }
        show(await api("status", key));
      });
    }
    field.oninput = () => {
      state = null;
      versions.replaceChildren();
      note.textContent = "Нажмите «Обновить» для проверки кода.";
      controls();
    };
    remote.onchange = () => { field.value = remote.value; refresh(); };
    versions.onchange = controls;
    reload.onclick = refresh;
    function requireSaved() {
      if (saving || snapshot() !== saved) throw Error("Сохраните местные изменения перед синхронизацией.");
    }
    push.onclick = () => perform(async () => {
      requireSaved();
      const result = await api("push", field.value);
      config.linked = field.value;
      activate(auto.checked ? config.linked : "");
      show(result);
      if (!result.incoming) note.textContent = "Записано в общую папку. Дождитесь синхронизации на другом устройстве.";
      if (warnings(result)) note.textContent += " " + warnings(result);
    });
    pull.onclick = () => perform(async () => {
      requireSaved();
      if (!confirm("Заменить местный монтаж выбранной версией? Предыдущий монтаж останется в истории.")) {
        show(state);
        return;
      }
      const result = await api("pull", field.value, {revision:versions.value, heads:state.heads});
      await importResult(result.project);
      saved = snapshot();
      buttons();
      activate(auto.checked ? field.value : "");
      d.close();
      toast("Версия сохранена на этом Mac. Отмена вернёт предыдущий монтаж. " + warnings(result), !!warnings(result));
    });
    await refresh();
  }
  registerTool({id:"sync", title:"Синхронизация проекта", group:"Проект", run:openSync});
})();
