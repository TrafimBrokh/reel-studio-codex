(() => {
  async function openMask() {
    const clip = current();
    if (clip?.kind !== "video" || locked.has(clip.track)) {
      toast("Выберите видеоклип на незаблокированной дорожке", true);
      return;
    }
    pause();
    const before = snapshot();
    const dialog = toolDialog("Умная маска", `
      <p class="tool-note">Нажмите на объект на первом кадре клипа. Лучше выбрать точку вдали от края.</p>
      <div style="display:flex;justify-content:center;gap:8px;align-items:center">
        <img alt="Первый кадр" hidden style="max-width:49%;max-height:46vh;cursor:crosshair">
        <img alt="Прозрачная маска" hidden style="max-width:49%;max-height:46vh;background:repeating-conic-gradient(#414955 0 25%,#242930 0 50%) 0 0/18px 18px">
      </div>
      <p class="tool-note" role="status">Загружаю кадр…</p>
      <div class="tool-actions"><button class="primary" disabled>Отследить и применить</button></div>`);
    const [frame, mask] = dialog.querySelectorAll("img");
    const status = dialog.querySelector('[role="status"]');
    const apply = dialog.querySelector(".tool-actions button");
    let point, busy = false;
    const call = action => request("tool/smart_mask", {project, action, id:clip.id, point});
    try {
      frame.src = (await call("frame")).image;
      frame.hidden = false;
      status.textContent = "Выберите объект на кадре";
    } catch (error) {
      status.textContent = error.message;
      return;
    }
    frame.onclick = async event => {
      if (busy) return;
      const rect = frame.getBoundingClientRect();
      point = [(event.clientX - rect.left)/rect.width, (event.clientY - rect.top)/rect.height];
      busy = apply.disabled = mask.hidden = true;
      status.textContent = "Выделяю объект…";
      try {
        mask.src = (await call("preview")).image;
        mask.hidden = apply.disabled = false;
        status.textContent = "Проверьте контур справа. Можно выбрать другую точку слева.";
      } catch (error) {
        status.textContent = error.message;
      } finally { busy = false; }
    };
    apply.onclick = async () => {
      if (busy || !point || before !== snapshot()) return;
      busy = apply.disabled = true;
      status.textContent = "Отслеживаю объект по кадрам. Исходный файл сохранится.";
      try {
        const result = await call("apply");
        if (!dialog.open || before !== snapshot()) return;
        await importResult(result.project);
        dialog.close();
        toast("Маска применена к клипу");
      } catch (error) {
        status.textContent = error.message;
      } finally { busy = apply.disabled = false; }
    };
  }
  registerTool({id:"smart-mask", title:"Умная маска", group:"Графика", run:openMask});
})();
