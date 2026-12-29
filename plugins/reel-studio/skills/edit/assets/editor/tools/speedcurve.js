(() => {
  "use strict";

  function seconds(points, length) {
    return points.reduce((sum, [t, a, hold], i) => {
      const [end, b] = points[i + 1] || [length, a];
      const factor = Math.abs(b-a) > 1e-8 ? Math.log1p((b-a)/a)/(b-a) : 1/a;
      return sum + hold + (end-t)*factor;
    }, 0);
  }

  function rateAt(points, time) {
    const next = points.findIndex(p => p[0] > time);
    if (next < 0) return points[points.length-1][1];
    const [t, a] = points[next-1], [end, b] = points[next];
    return a + (b-a)*(time-t)/(end-t);
  }

  async function speedCurve() {
    const clip = current();
    if (clip?.kind !== "video") return toast("Выберите видео на таймлайне", true);
    if (!movable()) return toast("Дорожка заблокирована", true);
    pause();
    const before = snapshot(), fps = project.fps || 30;
    const valid = () => current() === clip && snapshot() === before && movable();
    const send = (action, params = {}) =>
      request("tool/speedcurve", {action, id:clip.id, project, position, ...params});
    const info = await send("controls");
    if (!valid()) return;
    const {length, offset} = info;
    let points = info.points, cursor = info.cursor, selected = 0, drag = null, calculated = 0;
    points.forEach(([t], i) => { if (t <= cursor+1e-7) selected = i; });
    const dialog = toolDialog("Кривая скорости и стоп-кадры", `
      <fieldset style="border:0;margin:0;padding:0;min-width:0">
        <div class="tool-fields">
          <video muted playsinline preload="auto" aria-label="Исходный кадр"
            style="width:100%;height:125px;background:#0d0e10;border-radius:8px;object-fit:contain"></video>
          <div>
            <label>Исходник · <output></output>
              <input aria-label="Позиция в исходнике" type="range" min="0" max="${length}" step="any">
            </label>
            <div class="tool-actions">
              <button data-add class="secondary">+ Точка</button>
              <button data-freeze class="secondary">+ Стоп-кадр</button>
            </div>
          </div>
        </div>
        <p class="tool-note">Нажмите на график, чтобы добавить точку. Точки можно перетаскивать.
          Жёлтым отмечены стоп-кадры.</p>
        <svg viewBox="0 0 480 150" aria-label="Скорость по времени исходника"
          style="width:100%;display:block;touch-action:none;cursor:crosshair;background:#111217;border-radius:8px"></svg>
        <div class="tool-actions">
          <select aria-label="Точки кривой" style="flex:1"></select>
          <button data-eight>8×</button><button data-remove>Удалить точку</button>
        </div>
        <div class="tool-fields" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-top:12px">
          <label>Момент, с<input data-at type="number" step="any" min="0" max="${length}"></label>
          <label>Скорость, ×<input data-rate type="number" step="any" min=".25" max="20"></label>
          <label>Удержание, с<input data-hold type="number" step="any" min="0" max="3600"></label>
        </div>
        <div class="tool-actions">
          <label>Итог, с <input type="number" data-duration required min="${1/fps}" max="86400" step="any" style="width:108px"></label>
          <button data-fit class="secondary">Подогнать скорость</button>
        </div>
        <p class="tool-note">Скорость от 0,25× до 20×. На стоп-кадрах звук выключен.
          Соседние клипы останутся на месте. Исходник и результат сохранятся в медиатеке.</p>
        <video data-player playsinline hidden controls aria-label="Просмотр с изменённой скоростью"
          style="width:100%;height:220px;background:#0d0e10;border-radius:8px;object-fit:contain"></video>
        <div class="tool-actions">
          <button data-reset ${info.active ? "" : "hidden"}>Вернуть исходник</button>
          <button data-preview class="secondary">Просмотреть</button>
          <button data-apply class="primary">Применить</button>
        </div>
      </fieldset>
      <p class="tool-note" role="status" aria-live="polite"></p>`);
    const get = selector => dialog.querySelector(selector);
    const video = get("video"), player = get("[data-player]"), slider = get("input[type=range]"), graph = get("svg");
    const at = get("[data-at]"), rate = get("[data-rate]"), hold = get("[data-hold]");
    const duration = get("[data-duration]"), menu = get("select"), status = get("[role=status]");
    const x = t => 42 + 423*t/length, y = rate => 124-110*Math.log(rate*4)/Math.log(80);
    const sourceTime = () => offset + Math.min(cursor, Math.max(0, length-.000001));
    const showFrame = () => { if (video.readyState) video.currentTime = sourceTime(); };
    video.onloadedmetadata = showFrame;
    video.src = info.src;
    dialog.addEventListener("close", () => {
      for (const media of [video, player]) { media.removeAttribute("src"); media.load(); }
    });

    function draw() {
      const paths = [];
      points.forEach(([t], i) => {
        const end = points[i+1]?.[0] ?? length;
        for (let j = 0; j < 32; ++j) {
          const time = t+(end-t)*j/32;
          paths.push(x(time)+","+y(rateAt(points, time)));
        }
      });
      paths.push(x(length)+","+y(rateAt(points, length)));
      graph.innerHTML = [20, 4, 1, .25].map(r =>
        `<path d="M42 ${y(r)}H465" stroke="#32333b"/><text x="5" y="${y(r)+4}" fill="#b4b6c1" font-size="11">${r}×</text>`).join("") +
        `<text x="42" y="144" fill="#b4b6c1" font-size="11">0 с</text>
         <text x="465" y="144" text-anchor="end" fill="#b4b6c1" font-size="11">${pretty(length)} с</text>
         <polyline stroke="#80ebc6" stroke-width="2" fill="none" points="${paths.join(" ")}"/>
         <path d="M${x(cursor)} 8V130" stroke="#fff9" stroke-dasharray="3 3"/>` +
        points.map(([t, r, h], i) =>
          `<circle data-key="${i}" cx="${x(t)}" cy="${y(r)}" r="6" fill="${h ? "#ffcc67" : "#80ebc6"}"
            stroke="${i === selected ? "white" : "#17181d"}" stroke-width="${i === selected ? 3 : 1}" style="cursor:grab"/>`).join("");
      slider.value = cursor;
      get("output").textContent = pretty(cursor)+" / "+pretty(length)+" с";
      showFrame();
    }

    function refresh() {
      player.pause();
      player.hidden = true;
      draw();
      menu.innerHTML = points.map(([t, r, h], i) =>
        `<option value="${i}">${i+1} · ${pretty(t)} с · ${pretty(r)}×${h ? " · стоп "+pretty(h)+" с" : ""}</option>`).join("");
      menu.value = selected;
      [at.value, rate.value, hold.value] = points[selected];
      at.disabled = get("[data-remove]").disabled = selected === 0;
      const frames = Math.max(1, Math.floor(seconds(points, length)*fps+.5+1e-9));
      calculated = Math.max(1/fps, pretty(frames/fps, 6));
      duration.value = calculated;
      status.textContent = "";
    }

    function select(i) {
      selected = i;
      cursor = points[i][0];
      refresh();
    }
    function add(time, speed, freeze) {
      let i = points.findIndex(p => Math.abs(p[0]-time) <= 1e-7);
      if (i < 0) {
        if (points.length >= 64) {
          status.textContent = "На одной кривой может быть до 64 точек.";
          return false;
        }
        const key = [time, speed ?? rateAt(points, time), 0];
        points.push(key);
        points.sort((a, b) => a[0]-b[0]);
        i = points.indexOf(key);
      }
      if (freeze) points[i][2] ||= 1;
      select(i);
      if (freeze) hold.select();
      return true;
    }
    function readKey() {
      const t = at.valueAsNumber, r = rate.valueAsNumber, h = hold.valueAsNumber;
      if (!(t >= 0 && t <= length && t > (points[selected-1]?.[0] ?? -1)
            && t < (points[selected+1]?.[0] ?? Infinity) && r >= .25 && r <= 20 && h >= 0 && h <= 3600)) {
        status.textContent = "Проверьте время между соседними точками, скорость и удержание.";
        return false;
      }
      const changed = [t, r, h];
      if (points[selected].some((v, i) => v !== changed[i])) {
        points[selected] = changed;
        select(selected);
      }
      return true;
    }
    slider.oninput = () => {
      player.pause();
      cursor = slider.valueAsNumber;
      draw();
    };
    menu.onchange = () => select(Number(menu.value));
    get("[data-add]").onclick = () => add(cursor);
    get("[data-freeze]").onclick = () => add(cursor, undefined, true);
    get("[data-eight]").onclick = () => { rate.value = 8; readKey(); };
    get("[data-remove]").onclick = () => {
      if (selected) { points.splice(selected, 1); select(selected-1); }
    };
    for (const field of [at, rate, hold]) field.onchange = readKey;

    function pointer(event) {
      const p = new DOMPoint(event.clientX, event.clientY).matrixTransform(graph.getScreenCTM().inverse());
      const t = clamp((p.x-42)/423*length, 0, length);
      return [t, pretty(.25*Math.pow(80, clamp((124-p.y)/110, 0, 1)), 2)];
    }
    graph.onpointerdown = event => {
      if (get("fieldset").disabled || event.button !== 0) return;
      const i = event.target.dataset.key;
      if (i !== undefined) select(Number(i));
      else if (!add(...pointer(event))) return;
      graph.setPointerCapture(event.pointerId);
      drag = event.pointerId;
    };
    graph.onpointermove = event => {
      if (drag !== event.pointerId) return;
      const [t, r] = pointer(event);
      if (selected && t > points[selected-1][0] && t < (points[selected+1]?.[0] ?? Infinity))
        points[selected][0] = t;
      points[selected][1] = r;
      select(selected);
    };
    graph.onlostpointercapture = () => { drag = null; };

    async function run(action) {
      if (action !== "reset" && !readKey()) return;
      const target = duration.valueAsNumber;
      const fit = action !== "reset" && (action === "fit" || target !== calculated);
      if (fit && !duration.checkValidity()) return duration.reportValidity();
      player.pause();
      get("fieldset").disabled = true;
      status.textContent = action === "fit" ? "Рассчитываем скорость…" :
        action === "preview" ? "Готовим просмотр…" : "Обновляем клип…";
      try {
        const result = await send(action, {points, ...(fit ? {target} : {})});
        if (!dialog.open) return;
        if (!valid()) throw Error("Проект изменился. Откройте кривую заново.");
        if (action === "preview") {
          points = result.points;
          refresh();
          player.src = result.src;
          player.hidden = false;
          player.scrollIntoView({block:"nearest"});
          status.textContent = "Просмотр клипа до эффектов таймлайна.";
          await player.play().catch(() => { status.textContent += " Нажмите ▶."; });
        } else if (action === "fit") {
          points = result.points;
          refresh();
          status.textContent = "Скорости пересчитаны. Время удержания сохранено.";
        } else {
          await importResult(result.project);
          dialog.close();
        }
      } catch (error) {
        status.textContent = error.message;
      } finally {
        get("fieldset").disabled = false;
      }
    }
    for (const action of ["fit", "preview", "reset", "apply"]) get("[data-"+action+"]").onclick = () => run(action);
    refresh();
  }

  registerTool({id:"speedcurve", title:"Кривая скорости и стоп-кадры", group:"Монтаж", run:speedCurve});
})();
