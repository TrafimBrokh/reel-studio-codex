(() => {
  "use strict";
  const title = "Графика из чата";
  const example = "Анимируй текст «Старт» справа с 1 с на 3 с";
  const revision = "Замени текст на «Финиш», цвет #FFD966, снизу на 1 с позже";
  const paired = id => /^motion-[a-f0-9]{16}-(text|image)$/.test(id);
  const anchor = () => JSON.stringify([snapshot(), selected, position, getRange(), [...locked]]);

  // The main chat gets first choice of ordinary edits. Ignore words inside the copy.
  function matches({text, project, selected}) {
    const words = text.replace(/«[^»]*»|“[^”]*”|"[^"]*"|'[^']*'/gu, " ").toLowerCase();
    if (/[?]|референ|reference|(?:^|\s)(?:удали|разрежь|перейди|маркер|delete|split|seek|marker)(?:\s|$)/u.test(words)) return false;
    if (/(?:^|\s)(?:аними|анимаци|лого(?:тип|\s|$)|animat|logo\b)/u.test(words)) return true;
    const target = project.clips.find(c => c.id === selected);
    const motion = /(?:^|[\s,])(?:слева|справа|сверху|снизу|вверх|вниз|влево|вправо|прояв|пружин|подскок|отскок|вращ|без движения|плавно|from (?:the )?(?:left|right|top|bottom|above|below)|slide |fade|pop\b|bounce|spin\b|static\b)/u.test(words);
    if (motion && (/[«“"']/.test(text) || ["text","image"].includes(target?.kind))) return true;
    if (!paired(selected)) return false;
    if (/[«“"']|#[a-f0-9]{6}\b/i.test(text)) return true;
    return /(?:^|[\s,])(?:цвет|красн|син(?:и|е|ю|я)|зел[её]н|ч[её]рн|бел|ж[её]лт|оранжев|розов|фиолетов|голуб|длитель|начало|появлен|раньше|позже|быстрее|медленнее|шрифт|размер|поворот|статич|(?:с|в|за|на)\s*\d|(?:red|blue|green|black|white|yellow|orange|pink|purple|cyan|colou?r|duration|start|font|size|earlier|later|faster|slower|rotate|at|for|over)\b)/u.test(words);
  }

  window.reelMotionPlan = state => matches(state)
    ? request("tool/motion_chat", {...state, prompt:state.text, locked:[...locked]})
    : null;

  document.addEventListener("reel:chat-open", ({detail:{dialog, prompt}}) => {
    const suggestion = document.createElement("button");
    const revise = paired(selected);
    suggestion.textContent = revise ? "Изменить графику" : "Анимировать титр";
    suggestion.onclick = () => {
      prompt.value = revise ? revision : example;
      prompt.focus();
    };
    dialog.querySelector(".chatIdeas")?.append(suggestion);
  });

  // Preview only the affected layers. Do not seek, play or mutate the actual timeline.
  function preview(canvas, plan) {
    const {width:w, height:h, fps, background, clips} = plan.data;
    const items = clips.filter(c => plan.layers.includes(c.id)).sort((a,b) => a.track-b.track);
    const images = new Map();
    for (const clip of items) {
      if (clip.kind !== "image") continue;
      const image = new Image();
      image.src = asset(clip).src;
      images.set(clip.id, image);
    }
    const scale = Math.min(780/w, 420/h);
    canvas.width = Math.max(1, Math.round(w*scale));
    canvas.height = Math.max(1, Math.round(h*scale));
    const brush = canvas.getContext("2d");
    brush.scale(scale, scale);
    const start = Math.min(...items.map(c => c.at));
    const duration = Math.max(...items.map(c => c.at+c.duration)) - start;
    const origin = performance.now();
    let frame;
    function draw(now) {
      const elapsed = ((now-origin)/1000) % (Math.min(duration,5)+.4);
      const time = start + Math.min(duration-1/fps, Math.floor(elapsed*fps)/fps);
      brush.fillStyle = background || "#10141c";
      brush.fillRect(0,0,w,h);
      for (const c of items) {
        const t = time - c.at;
        if (t < 0 || t >= c.duration) continue;
        const tf = transform(c,t);
        brush.save();
        brush.translate(tf.x*w,tf.y*h);
        brush.rotate(tf.rotation*Math.PI/180);
        brush.scale(tf.scale,tf.scale);
        brush.globalAlpha = tf.opacity * Math.min(1,c.fadeIn?t/c.fadeIn:1,c.fadeOut?(c.duration-t)/c.fadeOut:1);
        if (c.kind === "text") {
          const size = c.fontSize || 64;
          brush.font = "bold " + size + "px Arial, sans-serif";
          brush.textAlign = "center";
          brush.textBaseline = "middle";
          brush.fillStyle = c.color || "#fff";
          brush.strokeStyle = "#101118";
          brush.lineWidth = size*.15;
          brush.lineJoin = "round";
          const lines = c.text.split("\n");
          lines.forEach((s,i) => {
            const y = (i-(lines.length-1)/2)*size*1.12;
            brush.strokeText(s,0,y,w*.86);
            brush.fillText(s,0,y,w*.86);
          });
        } else {
          const image = images.get(c.id);
          if (image.naturalWidth) {
            const k = Math.min(w/image.naturalWidth,h/image.naturalHeight);
            const iw = image.naturalWidth*k, ih = image.naturalHeight*k;
            brush.drawImage(image,-iw/2,-ih/2,iw,ih);
          }
        }
        brush.restore();
      }
      frame = requestAnimationFrame(draw);
    }
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }

  function run() {
    const d = toolDialog(title, `
      <div class="tool-fields">
        <label>Для новой анимации<select><option value="">По запросу</option></select></label>
        <label>Примеры<select data-examples>
          <option value="">Выберите запрос</option>
          <option>Добавить титр</option>
          <option>Логотип и текст</option>
          <option>Изменить графику</option>
        </select></label>
      </div>
      <p class="tool-note">Заключите текст в кавычки. Чтобы изменить графику, выделите её слой на таймлайне. Можно писать и по-английски.</p>
      <textarea maxlength="1200" aria-label="Запрос для графики"></textarea>
      <p class="tool-note" role="status"></p>
      <section hidden>
        <canvas aria-label="Предпросмотр графики" style="display:block;margin:auto;max-height:210px;max-width:100%"></canvas>
        <p class="tool-note">Эскиз первых пяти секунд графики. Проверьте переносы строк и эффекты на общем холсте.</p>
      </section>
      <div class="tool-actions"><button>Посмотреть</button><button class="primary" disabled>Применить</button></div>`);
    const [logo, examples] = d.querySelectorAll("select");
    const [review, apply] = d.querySelectorAll(".tool-actions button");
    const prompt = d.querySelector("textarea"), status = d.querySelector("[role=status]");
    const panel = d.querySelector("section");
    const presets = ["", example, "Добавь логотип и текст «Старт» слева за 0,7 с", revision];
    for (const image of assets.filter(a => a.kind === "image")) logo.add(new Option(image.name, image.path));
    prompt.placeholder = paired(selected) ? revision : example;
    const before = anchor();
    let stop, proposal, ticket = 0;
    function reset() {
      ticket++;
      stop?.();
      panel.hidden = apply.disabled = true;
      proposal = null;
      status.textContent = "";
      review.disabled = false;
    }
    d.addEventListener("close",reset,{once:true});
    examples.onchange = () => {
      prompt.value = presets[examples.selectedIndex];
      prompt.focus();
      reset();
    };
    prompt.oninput = logo.onchange = reset;
    review.onclick = async () => {
      reset();
      const seq = ticket;
      review.disabled = true;
      try {
        const next = await request("tool/motion_chat", {
          project, selected, position, range:getRange(), locked:[...locked],
          prompt:prompt.value.trim(), logo:logo.value || undefined
        });
        if (!d.open || seq !== ticket) return;
        if (before !== anchor()) throw Error("Монтаж изменился. Откройте инструмент заново.");
        stop = preview(panel.querySelector("canvas"),next);
        proposal = next;
        panel.hidden = apply.disabled = false;
        status.textContent = next.description;
      } catch (e) {
        if (seq === ticket) status.textContent = e.message;
      } finally {
        if (seq === ticket) review.disabled = false;
      }
    };
    apply.onclick = () => {
      if (!proposal || before !== anchor()) {
        reset();
        status.textContent = "Монтаж изменился. Откройте инструмент заново.";
        return;
      }
      edit(() => { project = proposal.data; selected = proposal.active; position = proposal.focus; });
      d.close();
      toast("Графика обновлена · ⌘Z для отмены");
    };
    prompt.focus();
  }
  registerTool({id:"motion-chat", title, group:"Графика", run});
})();
