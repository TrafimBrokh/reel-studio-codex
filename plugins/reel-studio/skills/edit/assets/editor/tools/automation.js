(() => {
  "use strict";
  const title = "Ключи громкости и эффектов";
  const names = {volume:"Громкость", strength:"Сила эффекта", saturation:"Насыщенность",
                 contrast:"Контраст", brightness:"Яркость"};

  // The renderer applies the preset first, then the three independent controls.
  window.automationFilter = (effect, tf, size) => {
    const s = tf.strength ?? 1;
    const filters = [];
    if (s > 0) {
      switch (effect) {
        case "mono": filters.push(`grayscale(${s})`); break;
        case "warm": filters.push(`sepia(${.25*s}) saturate(${1+.2*s})`); break;
        case "cool": filters.push(`hue-rotate(${15*s}deg) saturate(${1+.1*s})`); break;
        case "vivid": filters.push(`saturate(${1+.45*s}) contrast(${1+.1*s})`); break;
        case "blur": filters.push(`blur(${.012*size*s}px)`); break;
      }
    }
    for (const [field, css] of [["saturation","saturate"],["contrast","contrast"],["brightness","brightness"]]) {
      if ((tf[field] ?? 1) !== 1) filters.push(`${css}(${tf[field]})`);
    }
    return filters.join(" ") || "none";
  };

  function run() {
    const clip = current();
    if (!clip || clip.kind === "text") return toast("Выберите видео, изображение или звук.");
    if (locked.has(clip.track)) return toast("Дорожка заблокирована.");
    pause();
    const fields = [];
    if (isTimed(clip) && asset(clip)?.audio !== false) fields.push("volume");
    if (clip.kind !== "audio") fields.push("strength", "saturation", "contrast", "brightness");
    if (!fields.length) return toast("У клипа нет звуковой дорожки.");
    const panel = toolDialog(title, `
      <div class="tool-fields">
        <label>Параметр<select name="field">${fields.map(f => `<option value="${f}">${names[f]}</option>`).join("")}</select></label>
        <label>От начала клипа, с<input name="time" type="number" step="any" min="0" max="${clip.duration}" required></label>
        <label>Значение, %<input name="amount" type="number" min="0" step="any" required></label>
      </div>
      <p class="tool-note" role="status"></p>
      <div class="keyList"></div>
      <div class="tool-actions">
        <button data-remove>Удалить ключ</button>
        <button data-save class="primary">Добавить ключ</button>
      </div>`);
    const get = selector => panel.querySelector(selector);
    const field = get('[name="field"]'), time = get('[name="time"]'), amount = get('[name="amount"]');
    const remove = get("[data-remove]"), save = get("[data-save]");
    let t = clipTime(clip);

    const points = () => (clip.keyframes || []).filter(key => key[field.value] !== undefined);
    const here = key => Math.abs(key.t - t) < .00001;

    function display() {
      time.value = Math.min(clip.duration, pretty(t, 6));
      const f = field.value;
      amount.max = f === "strength" ? 100 : 200;
      amount.value = pretty(100 * transform(clip, t)[f]);
      const list = get(".keyList");
      list.replaceChildren();
      remove.disabled = !points().some(here);
      save.textContent = remove.disabled ? "Добавить ключ" : "Обновить ключ";
      get('[role="status"]').textContent = f === "strength" && (!clip.effect || clip.effect === "none")
        ? "Чтобы увидеть изменение силы, выберите эффект в разделе «Оформление»."
        : "Между ключами значение меняется плавно. Нажмите на ключ, чтобы перейти к нему.";
      for (const key of points()) {
        const button = document.createElement("button");
        button.classList.toggle("active", here(key));
        button.textContent = `${clock(key.t)} · ${pretty(100 * key[f])}%`;
        button.onclick = () => move(key.t);
        list.append(button);
      }
    }

    function move(seconds) {
      t = seconds;
      seek(clip.at + t);
      display();
    }

    function change(deleting) {
      if (!time.reportValidity() || (!deleting && !amount.reportValidity())) return;
      const f = field.value;
      edit(() => {
        const keys = clip.keyframes ??= [];
        if (deleting) {
          for (const key of keys.filter(here)) delete key[f];
          clip.keyframes = keys.filter(key => Object.keys(key).length > 1);
        } else {
          const key = keys.find(here);
          if (key) key[f] = +amount.value / 100;
          else keys.push({t, [f]: +amount.value / 100});
          keys.sort((a, b) => a.t - b.t);
        }
      });
      display();
    }

    field.onchange = display;
    time.onchange = () => {
      if (time.reportValidity()) move(Math.min(clip.duration, snapTime(+time.value)));
    };
    save.onclick = () => change(false);
    remove.onclick = () => change(true);
    display();
  }
  registerTool({id:"automation", title, group:"Монтаж", run});
})();
