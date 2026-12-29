"use strict";
(() => {
  const title = "Центр задач";
  const kinds = {analysis:"Проверка монтажа", captions:"Субтитры SRT", render:"Экспорт MP4"};
  const states = {scheduled:"По расписанию", approved:"Подтверждена", queued:"В очереди", running:"В работе",
                  waiting:"Нужен ответ", failed:"Ошибка", done:"Готово", cancelled:"Отменена"};
  const periods = {0:"Один раз", 3600:"Каждый час", 86400:"Каждые 24 часа", 604800:"Каждые 7 дней"};
  const options = map => Object.entries(map).map(([v,t]) => `<option value="${v}">${t}</option>`).join("");
  const date = t => new Date(t*1000).toLocaleString("ru-RU");
  const rank = {waiting:0, running:1, approved:2, queued:2, scheduled:3, failed:4, done:5, cancelled:6};
  const shown = new Map();
  let dialog, tasks = [], editing = null, alerts = false, previous = "", timer, revision = 0, sending = false;
  const $d = s => dialog.querySelector(s);
  const banner = document.createElement("button");
  banner.className = "primary";
  banner.hidden = true;
  banner.setAttribute("aria-live","polite");
  Object.assign(banner.style,{position:"fixed",bottom:"18px",right:"18px",maxWidth:"75vw",zIndex:"21",
                              whiteSpace:"normal",height:"auto",padding:"12px"});
  document.body.append(banner);

  function announce() {
    const unread = tasks.filter(t => t.notice);
    banner.hidden = !unread.length || !!dialog?.open;
    if (!unread.length) return;
    const first = unread[0];
    banner.textContent = first.state === "waiting" ? "Ответить · "+first.title : "Задачи · "+unread.length+" новых";
    banner.onclick = () => openPanel(first.id);
    for (const t of unread) {
      if (shown.get(t.id) === t.notice) continue;
      shown.set(t.id,t.notice);
      if (alerts && Notification.permission === "granted") {
        try {
          const note = new Notification(t.title, {
            body:t.state==="failed"?"Ошибка. Откройте задачу для проверки.":t.message, tag:t.id
          });
          note.onclick = () => { window.focus(); note.close(); openPanel(t.id); };
        } catch { alerts = false; }
      }
    }
  }

  function showTasks(data) {
    tasks = data.tasks.sort((a,b) => rank[a.state]-rank[b.state] || a.due-b.due);
    announce();
    const key = JSON.stringify(tasks);
    if (!dialog?.open || key === previous) return;
    previous = key;
    const list = $d("[data-list]");
    list.replaceChildren();
    if (!tasks.length) list.textContent = "Пока нет задач";
    for (const t of tasks) {
      const row = document.createElement("section");
      row.id = "task-"+t.id;
      row.style.cssText = "border-top:1px solid var(--line);padding:14px 0;overflow-wrap:anywhere;scroll-margin-top:55px";
      const head = document.createElement("strong");
      head.textContent = (t.notice?"● ":"")+t.title+" · "+states[t.state];
      const details = document.createElement("p");
      details.className = "tool-note";
      details.textContent = [
        kinds[t.kind]+" · "+periods[t.interval]+(t.confirm?" · С подтверждением":""),
        t.state==="scheduled" && "Следующий запуск · "+date(t.due),
        t.started && "Последний запуск · "+date(t.started)+" · Всего "+t.runs,
        t.result && "Последний файл · "+date(t.completed),
        t.message
      ].filter(Boolean).join("\n");
      const actions = document.createElement("div");
      actions.className = "tool-actions";
      actions.style.justifyContent = "flex-start";
      const button = (text, fn, primary=false) => {
        const b = document.createElement("button");
        b.textContent = text; b.onclick = fn;
        if (primary) b.className = "primary";
        actions.append(b);
      };
      const act = (action, answer) => send({action, answer, id:t.id, notice:t.notice});
      if (t.state==="waiting") {
        button("Запустить",()=>act("reply","run"),true);
        button("Через 10 мин",()=>act("reply","later"));
        if (t.interval) button("Пропустить",()=>act("reply","skip"));
      } else if (t.notice) button("Прочитано",()=>act("read"));
      if (t.result) button("Скачать "+t.filename,()=>act("download"),true);
      const finished = ["done","cancelled","failed"].includes(t.state);
      if (t.state==="scheduled" || finished)
        button(finished?"Повторить":"Запустить сейчас",()=>act("start"));
      if (t.state!=="running") button("Изменить",()=>form(t));
      if (finished) button("Убрать из списка",()=>act("remove"));
      else button("Отменить",()=>act("cancel"));
      row.append(head,details,actions); list.append(row);
    }
  }

  function later() {
    clearTimeout(timer);
    timer = setTimeout(pollTasks, dialog?.open?1500:7000);
  }
  async function pollTasks() {
    if (sending) return;
    const seen = ++revision;
    try {
      const data = await request("tasks");
      if (seen === revision) showTasks(data);
    } catch (e) {
      if (seen === revision && dialog?.open) {
        try { showTasks(await request("tool/tasks",{action:"list",project})); }
        catch (err) { if (dialog?.open) $d("[role=alert]").textContent = err.message; }
      }
    } finally { later(); }
  }
  async function send(data) {
    if (sending) return;
    sending = true;
    ++revision;
    const err = $d("[role=alert]");
    err.textContent = "";
    try {
      const result = await request("tool/tasks",{project,...data});
      if (data.action==="download") {
        const a = document.createElement("a");
        a.href = result.url; a.download = result.filename; a.click();
      } else {
        if (dialog?.open && (data.action==="create" || data.action==="edit" ||
                             (data.action==="remove" && editing===data.id))) form();
        showTasks(result);
      }
    } catch (e) { err.textContent = e.message; err.scrollIntoView({block:"nearest"}); }
    finally { sending = false; later(); }
  }

  function form(task) {
    editing = task?.id;
    const f = $d("form");
    f.reset();
    f.elements.label.value = task?.title || "";
    f.elements.kind.value = task?.kind || "analysis";
    f.elements.interval.value = task?.interval || 0;
    f.elements.confirmRun.checked = task?.confirm || false;
    if (task?.state==="scheduled") {
      const d = new Date(task.due*1000);
      f.elements.due.value = new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,19);
    }
    $d("[data-new]").hidden = !editing;
    $d("[type=submit]").textContent = editing?"Обновить задачу":"Добавить задачу";
    if (editing) { dialog.scrollTop = 0; f.elements.label.focus(); }
  }

  function openPanel(focusId) {
    if (!dialog?.open) {
      dialog = toolDialog(title,`
        <form>
          <div class="tool-fields">
            <label>Действие<select name="kind">${options(kinds)}</select></label>
            <label>Название<input name="label" maxlength="80" placeholder="Как у действия"></label>
            <label>Местное время, пусто — сейчас<input type="datetime-local" step="1" name="due"></label>
            <label>Повтор<select name="interval">${options(periods)}</select></label>
          </div>
          <p><label><input type="checkbox" name="confirmRun"> Спрашивать перед каждым запуском</label></p>
          <p class="tool-note">Задачи по очереди берут последнюю сохранённую версию. Оставьте сервер редактора запущенным. Пропущенные повторы выполнятся один раз при открытии проекта.</p>
          <div class="tool-actions">
            <button type="button" data-alerts>Уведомления браузера</button>
            <button type="button" data-new hidden>Новая задача</button>
            <button type="submit" class="primary">Добавить задачу</button>
          </div>
        </form>
        <p class="tool-note" role="alert"></p>
        <div data-list></div>`);
      previous = "";
      dialog.addEventListener("close",()=>{announce(); later();},{once:true});
      const toggle = $d("[data-alerts]");
      toggle.hidden = !("Notification" in window);
      if (alerts) toggle.textContent = "Отключить уведомления";
      toggle.onclick = async () => {
        try {
          alerts = !alerts && (await Notification.requestPermission()) === "granted";
          toggle.textContent = alerts?"Отключить уведомления":"Уведомления браузера";
          if (Notification.permission!=="granted") throw Error("Доступ к уведомлениям закрыт в браузере.");
        } catch (e) { if (dialog.open) $d("[role=alert]").textContent = e.message; }
      };
      $d("[data-new]").onclick = () => form();
      form();
      $d("form").onsubmit = e => {
        e.preventDefault();
        const fields = e.target.elements, kind = fields.kind.value;
        const due = fields.due.value ? +new Date(fields.due.value) : null;
        if (due!==null && (!Number.isFinite(due) || due<Date.now()-60000)) {
          $d("[role=alert]").textContent = "Укажите время в будущем."; return;
        }
        if (snapshot()!==saved) {
          $d("[role=alert]").textContent = "Сначала сохраните изменения в редакторе."; return;
        }
        send({action:editing?"edit":"create", id:editing, title:fields.label.value.trim()||kinds[kind], kind,
              due:due===null?null:Math.floor(due/1000), interval:+fields.interval.value, confirm:fields.confirmRun.checked});
      };
      showTasks({tasks});
      pollTasks();
    }
    if (focusId) document.getElementById("task-"+focusId)?.scrollIntoView({block:"nearest"});
  }
  registerTool({id:"tasks",title,group:"Проект",run:()=>openPanel()});
  pollTasks();
})();
