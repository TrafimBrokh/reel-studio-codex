(() => {
  "use strict";
  // A square, 512-unit local artboard. Each point is [x,y] or [x,y,inX,inY,outX,outY].
  const bound = n => Math.max(0, Math.min(512, n));
  const clone = obj => JSON.parse(JSON.stringify(obj));
  const anchor = p => p.slice(0, 2);
  const incoming = p => p.length === 6 ? p.slice(2, 4) : anchor(p);
  const outgoing = p => p.length === 6 ? p.slice(4) : anchor(p);
  const midpoint = (a, b) => [(a[0]+b[0])/2, (a[1]+b[1])/2];

  function preset(shape) {
    const points = {
      rectangle: [[64,120], [448,120], [448,392], [64,392]],
      ellipse: [[256,64,150,64,362,64], [448,256,448,150,448,362],
                [256,448,362,448,150,448], [64,256,64,362,64,150]],
      star: Array.from({length:10}, (_,i) => {
        const a = i*Math.PI/5, r = i%2 ? 92 : 204;
        return [Math.round(256+r*Math.sin(a)), Math.round(256-r*Math.cos(a))];
      }),
      arrow: [[48,207], [304,207], [304,100], [470,256], [304,412], [304,305], [48,305]],
      line: [[52,390], [460,122]],
      path: []
    };
    return {shape, points:points[shape], closed:shape !== "line" && shape !== "path"};
  }

  // De Casteljau subdivision inserts a new anchor without changing the existing curve.
  function split(points, index) {
    const next = (index+1)%points.length, a = points[index], b = points[next];
    if (a.length === 2 && b.length === 2) {
      points.splice(index+1, 0, midpoint(a, b));
      return;
    }
    const p = midpoint(a, outgoing(a)), q = midpoint(outgoing(a), incoming(b));
    const r = midpoint(incoming(b), b), u = midpoint(p, q), v = midpoint(q, r);
    points[index] = [...anchor(a), ...incoming(a), ...p];
    points[next] = [...anchor(b), ...r, ...outgoing(b)];
    points.splice(index+1, 0, [...midpoint(u, v), ...u, ...v]);
  }

  function run() {
    pause();
    const clip = current()?.kind === "image" && current().vector ? current() : null;
    const track = clip ? clip.track : nextLayer();
    if (locked.has(track)) return toast("Дорожка заблокирована", true);
    let path = clip ? clone(clip.vector) :
      {...preset("star"), fill:"#80ebc6", stroke:"#131c1c", width:6};
    if (!Array.isArray(path.points) || path.points.length > 128 ||
        path.points.some(p => !Array.isArray(p) || ![2,6].includes(p.length) ||
          p.some(v => !Number.isFinite(v) || v !== bound(v)))) {
      return toast("Неверные точки векторного слоя", true);
    }
    const box = toolDialog(clip ? "Изменить векторный слой" : "Новый векторный слой", `
      <div class="tool-actions" style="margin-top:0">
        <select data-v="shape" aria-label="Фигура" style="flex:1">
          <option value="rectangle">Прямоугольник</option><option value="ellipse">Эллипс</option>
          <option value="star">Звезда</option><option value="arrow">Стрелка</option>
          <option value="line">Линия</option><option value="path">Свой контур</option>
        </select>
        <button data-v="pen">Перо</button>
        <button data-v="undo" aria-label="Отменить">↶</button>
        <button data-v="redo" aria-label="Повторить">↷</button>
      </div>
      <canvas data-v="board" width="1024" height="1024" aria-label="Контур и направляющие Безье"
        style="display:block;width:min(100%,39vh);margin:10px auto;touch-action:none;cursor:crosshair;
        background:repeating-conic-gradient(#292d35 0 25%,#20232b 0 50%) 0 / 24px 24px"></canvas>
      <div class="tool-actions">
        <button data-v="closed">Замкнуть</button><button data-v="curve">Сгладить</button>
        <button data-v="insert">+ Точка</button><button data-v="remove">− Точка</button>
      </div>
      <p class="tool-note">Тяните точки и направляющие. Перо добавляет точки, протяжка задаёт изгиб.</p>
      <div class="tool-fields" style="grid-template-columns:repeat(3,minmax(0,1fr))">
        <div><button data-v="fillOn">Заливка</button>
          <input type="color" data-v="fill" aria-label="Цвет заливки"></div>
        <div><button data-v="strokeOn">Обводка</button>
          <input type="color" data-v="stroke" aria-label="Цвет обводки"></div>
        <label>Толщина<input type="number" min=".25" max="96" step=".25" data-v="width"></label>
      </div>
      <p class="tool-note" role="alert" data-v="message"></p>
      <div class="tool-actions"><button data-v="apply" class="primary">
        ${clip ? "Применить" : "Добавить на таймлайн"}</button></div>`);
    const ui = Object.fromEntries([...box.querySelectorAll("[data-v]")].map(el => [el.dataset.v, el]));
    const canvas = ui.board, ctx = canvas.getContext("2d");
    ctx.scale(2, 2);
    const past = [], future = [];
    let index = 0, pen = false, drag = null;

    function dot([x,y], r, color) {
      ctx.beginPath();
      ctx.arc(x,y,r,0,Math.PI*2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = "#0e1520";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    function draw() {
      ctx.clearRect(0,0,512,512);
      const points = path.points;
      if (!points.length) return;
      ctx.beginPath();
      ctx.moveTo(...anchor(points[0]));
      for (let i=1; i<points.length + Number(path.closed); i++) {
        const a = points[i-1], b = points[i%points.length];
        ctx.bezierCurveTo(...outgoing(a), ...incoming(b), ...anchor(b));
      }
      if (path.closed) ctx.closePath();
      if (path.closed && path.fill) {
        ctx.fillStyle = path.fill;
        ctx.fill("evenodd");
      }
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.strokeStyle = path.stroke || "#98b6f5";
      ctx.lineWidth = path.stroke ? path.width : 1;
      if (!path.stroke) ctx.setLineDash([4,5]);
      ctx.stroke();
      ctx.setLineDash([]);
      const active = points[index];
      if (active?.length === 6) {
        ctx.strokeStyle = "#ffc375";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(...incoming(active));
        ctx.lineTo(...anchor(active));
        ctx.lineTo(...outgoing(active));
        ctx.stroke();
        dot(incoming(active), 6, "#ffc375");
        dot(outgoing(active), 6, "#ffc375");
      }
      points.forEach((point,i) => dot(point, i===index ? 8 : 6, i===index ? "#80ebc6" : "white"));
    }

    function update() {
      const n = path.points.length;
      index = Math.max(0, Math.min(index, n-1));
      ui.undo.disabled = !past.length;
      ui.redo.disabled = !future.length;
      ui.shape.value = path.shape;
      ui.width.value = path.width;
      ui.width.disabled = !path.stroke;
      ui.fill.value = path.fill || ui.fill.value || "#80ebc6";
      ui.stroke.value = path.stroke || ui.stroke.value || "#ffffff";
      ui.fillOn.disabled = ui.fill.disabled = !path.closed;
      ui.closed.textContent = path.closed ? "Разомкнуть" : "Замкнуть";
      ui.curve.textContent = path.points[index]?.length === 6 ? "Сделать угол" : "Сгладить";
      ui.remove.disabled = ui.curve.disabled = !n;
      ui.insert.disabled = n >= 128 || n < 2 || (!path.closed && index === n-1);
      for (const [b,on] of [[ui.pen,pen],[ui.fillOn,path.closed && path.fill],[ui.strokeOn,path.stroke]]) {
        b.classList.toggle("active", !!on);
        b.setAttribute("aria-pressed", String(!!on));
      }
      const error = n < (path.closed ? 3 : 2) ? "Добавьте точки пером." :
        !path.stroke && !(path.fill && path.closed) ? "Включите заливку или обводку." : "";
      ui.message.textContent = error || `Точек: ${n} / 128`;
      ui.apply.disabled = !!error;
      draw();
    }

    function remember(before) {
      if (JSON.stringify(before) !== JSON.stringify(path)) {
        past.push(before);
        if (past.length > 60) past.shift();
        future.length = 0;
      }
      update();
    }
    function change(fn) {
      const before = clone(path);
      fn();
      remember(before);
    }
    function travel(from, to) {
      if (!from.length || drag) return;
      to.push(path);
      path = from.pop();
      update();
    }
    ui.undo.onclick = () => travel(past, future);
    ui.redo.onclick = () => travel(future, past);
    ui.shape.onchange = () => change(() => {
      Object.assign(path, preset(ui.shape.value));
      index = 0;
      pen = !path.points.length;
      if (!path.closed && !path.stroke) path.stroke = path.fill || "#ffffff";
    });
    ui.pen.onclick = () => { pen = !pen; update(); };
    ui.closed.onclick = () => change(() => { path.closed = !path.closed; path.shape = "path"; });
    ui.remove.onclick = () => change(() => {
      path.points.splice(index,1);
      path.shape = "path";
      if (!path.points.length) pen = true;
    });
    ui.insert.onclick = () => change(() => {
      split(path.points,index++);
      path.shape = "path";
    });
    ui.curve.onclick = () => change(() => {
      const p = path.points[index], [x,y] = p;
      path.points[index] = p.length === 6 ? [x,y] : [x,y,bound(x-55),y,bound(x+55),y];
      path.shape = "path";
    });
    for (const name of ["fill", "stroke"]) {
      ui[name+"On"].onclick = () => change(() => { path[name] = path[name] ? null : ui[name].value; });
      ui[name].onchange = () => change(() => { path[name] = ui[name].value; });
    }
    ui.width.onchange = () => change(() => {
      path.width = Math.max(.25, Math.min(96, Number(ui.width.value) || 6));
    });
    box.onkeydown = event => {
      if (!ui.apply.inert && (event.metaKey || event.ctrlKey) && event.code === "KeyZ") {
        event.preventDefault();
        (event.shiftKey ? ui.redo : ui.undo).click();
      }
    };

    function coords(event) {
      const rect = canvas.getBoundingClientRect();
      return [bound((event.clientX-rect.left)*512/rect.width), bound((event.clientY-rect.top)*512/rect.height)];
    }
    canvas.onpointerdown = event => {
      if (drag || event.button !== 0) return;
      const [x,y] = coords(event);
      const near = p => Math.hypot(p[0]-x,p[1]-y) < 10*512/canvas.getBoundingClientRect().width;
      const pts = path.points, active = pts[index], before = clone(path);
      const hit = pts.findIndex(near);
      let offset = 0, added = false;
      if (hit >= 0) index = hit;
      else if (active?.length === 6 && near(incoming(active))) offset = 2;
      else if (active?.length === 6 && near(outgoing(active))) offset = 4;
      else if (pen && pts.length < 128) {
        index = pts.push([x,y])-1;
        path.shape = "path";
        added = true;
      } else return;
      drag = {id:event.pointerId, before, x,y, offset, added, start:pts[index].slice()};
      canvas.setPointerCapture(event.pointerId);
      update();
    };
    canvas.onpointermove = event => {
      if (drag?.id !== event.pointerId) return;
      const [x,y] = coords(event), {start,offset,added} = drag;
      const dx = x-drag.x, dy = y-drag.y;
      if (added) {
        path.points[index] = Math.hypot(dx,dy) < 3 ? start :
          [...start, bound(start[0]-dx), bound(start[1]-dy), x,y];
      } else {
        path.points[index] = start.map((v,i) =>
          !offset || i === offset || i === offset+1 ? bound(v + (i%2 ? dy : dx)) : v);
      }
      if (dx || dy) path.shape = "path";
      draw();
    };
    canvas.onpointerup = canvas.onpointercancel = canvas.onlostpointercapture = event => {
      if (drag?.id !== event.pointerId) return;
      const {before} = drag;
      drag = null;
      remember(before);
    };

    ui.apply.onclick = async () => {
      const before = snapshot(), time = snapTime(position);
      const body = {project, vector:path, id:clip?.id, track, at:time,
                    duration:Math.min(3, Math.max(0, snapTime(length()-time))) || 3};
      ui.apply.disabled = true;
      ui.message.textContent = "Создаём изображение…";
      for (const el of Object.values(ui)) el.inert = true;
      try {
        const reply = await request("tool/vectors", body);
        if (!box.open) return;
        if (before !== snapshot()) throw Error("Проект изменился. Откройте слой заново.");
        await importResult(reply.project);
        choose(reply.id);
        seek(clip && (time < clip.at || time >= clip.at+clip.duration) ? clip.at : time);
        box.close();
      } catch (error) {
        for (const el of Object.values(ui)) el.inert = false;
        ui.apply.disabled = false;
        ui.message.textContent = error.message;
      }
    };
    update();
  }

  registerTool({id:"vectors", title:"Векторный слой", group:"Графика", run});
})();
