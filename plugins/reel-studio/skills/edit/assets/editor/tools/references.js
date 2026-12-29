(() => {
  "use strict";
  const transitionNames = {cut:"Прямая склейка", dip:"Через затемнение", flash:"Вспышка", dissolve:"Наплыв"};
  const time = value => String(Math.round(value * 1000) / 1000);
  const pictures = c => ["video", "image"].includes(c.kind);

  function candidates(data, mode, range) {
    const list = data.clips.filter(c => mode === "text" ? c.kind === "text" : pictures(c))
      .sort((a,b) => a.track-b.track || a.at-b.at);
    return list.filter((c,i) => {
      if (locked.has(c.track)) return false;
      if (range && (c.at >= range.end || (mode === "text" ? c.at+c.duration <= range.start : c.at < range.start))) return false;
      if (mode === "text") return true;
      const prev = list[i-1];
      return prev && prev.track === c.track && Math.abs(prev.at+prev.duration-c.at) <= .5/(data.fps||30);
    });
  }

  function description(detail, count) {
    const style = detail.titleStyle, transition = detail.transition;
    const label = style ? [
      style.family + (style.bold ? " · жирный" : " · обычный"),
      detail.fontSize+" пкс", detail.color,
      "Центр "+Math.round(detail.x*100)+"% × "+Math.round(detail.y*100)+"%",
      "Обводка "+Math.round(style.outline*100)+"%", style.shadow ? "С тенью" : "Без тени"
    ].join(" · ") : transitionNames[transition.kind]+(transition.seconds ? " · "+time(transition.seconds)+" с" : "");
    const note = transition?.kind === "dissolve" ? "Добавится слой без звука. Без запаса до склейки возможен повтор кадров." :
      transition?.kind === "cut" ? "Клипы уже соединены напрямую." : "";
    return ["Образец · "+time(detail.at)+" с", label, note, count ? "Выбрано клипов · "+count : ""].filter(Boolean).join("\n");
  }

  async function inspect(data, asset, mode, start, end, rows) {
    if (!asset || asset.kind !== "video") throw Error("Выберите видео из медиатеки.");
    if (!Number.isFinite(start) || (end !== null && !Number.isFinite(end))) throw Error("Укажите время в секундах.");
    return request("tool/references", {project:data, path:asset.path, mode, start, end, ids:rows.map(c=>c.id)});
  }

  function open() {
    const links = Array.isArray(project.referenceLinks) ? project.referenceLinks : [];
    const linked = a => links.some(r=>r?.path===a.path);
    const videos = assets.filter(a=>a.kind==="video").sort((a,b)=>Number(linked(b))-Number(linked(a)));
    if (!videos.length) throw Error("Сначала импортируйте видео в медиатеку.");
    const d = toolDialog("Стиль фрагмента", `
      <div class="tool-fields">
        <label>Видеообразец<select class="source"></select></label>
        <label>Что перенести<select class="mode"><option value="text">Оформление текста</option>
          <option value="transition">Переход</option></select></label>
      </div>
      <video muted controls playsinline preload="metadata" style="width:100%;height:190px;background:#111;border-radius:8px;margin:12px 0"></video>
      <div class="tool-actions" style="margin:0 0 12px">
        <button class="prev">−1 кадр</button><button class="next">+1 кадр</button>
        <small>Шаг по частоте проекта</small>
      </div>
      <div class="tool-fields">
        <label>Момент или начало, с<input type="number" step="any" min="0" value="0"></label>
        <label>Конец, с<input type="number" step="any" min="0" placeholder="Только кадр"></label>
        <label style="grid-column:1/-1">Куда применить<select class="target"></select></label>
      </div>
      <p class="tool-note">Для отрезка берём центральный кадр. Результат приблизительный. Длина монтажа и звук сохранятся.</p>
      <p role="status" class="tool-note"></p>
      <div class="tool-actions"><button>Распознать</button><button class="primary" disabled>Применить</button></div>`);
    const src = d.querySelector(".source"), mode = d.querySelector(".mode"), target = d.querySelector(".target");
    const video = d.querySelector("video"), [start,end] = d.querySelectorAll("input");
    const [scan,apply] = d.querySelectorAll(".tool-actions:last-child button"), status = d.querySelector("[role=status]");
    const initial = snapshot();
    let pending = null, serial = 0, rows = [];
    function reset() {
      pending=null; ++serial; apply.disabled=true; status.textContent="";
    }
    function targets() {
      reset();
      rows = candidates(project,mode.value,null);
      target.replaceChildren(new Option("Только распознать",""));
      if (rows.length) target.add(new Option(mode.value==="text" ? "Все доступные титры" : "Все доступные склейки","all"));
      rows.forEach((c,i) => target.add(new Option((c.track+1)+" · "+clock(c.at)+" · "+title(c).slice(0,55),String(i))));
      const index = rows.findIndex(c=>c.id===selected);
      if (index>=0) target.value=String(index);
      else if (rows.length===1) target.value="0";
    }
    videos.forEach((a,i)=>src.add(new Option((linked(a)?"★ ":"")+a.name,String(i))));
    function load() {
      reset(); video.pause(); start.value="0"; end.value="";
      const a=videos[Number(src.value)];
      start.max=end.max=String(a.duration); video.src=a.src;
    }
    if (pictures(current()||{}) && candidates(project,"transition",null).some(c=>c.id===selected)) mode.value="transition";
    src.onchange=load; mode.onchange=targets; target.onchange=reset;
    d.addEventListener("close",()=>{++serial;video.pause();video.removeAttribute("src");},{once:true});
    start.oninput=end.oninput=()=>{
      reset(); video.pause();
      const a=start.valueAsNumber, b=end.valueAsNumber;
      const center=Number.isFinite(b)?(a+b)/2:a;
      if(Number.isFinite(center)&&center>=0&&center<video.duration)video.currentTime=center;
    };
    function follow() {
      if(!video.paused){
        reset();end.value="";start.value=time(video.currentTime);
      }
    }
    video.ontimeupdate=follow;
    function step(direction) {
      video.pause();reset();end.value="";
      const fps=project.fps||30, limit=Math.max(0,videos[Number(src.value)].duration-1/fps);
      const t=clamp((Math.round(video.currentTime*fps)+direction)/fps,0,limit);
      start.value=String(t); video.currentTime=t;
    }
    d.querySelector(".prev").onclick=()=>step(-1);
    d.querySelector(".next").onclick=()=>step(1);
    video.onpause=()=>{
      if(d.open && !end.value && Math.abs(start.valueAsNumber-video.currentTime)>.01){
        reset();start.value=time(video.currentTime);
      }
    };
    video.onseeked=()=>{
      const a=start.valueAsNumber, b=end.valueAsNumber;
      if(Math.abs(video.currentTime-(Number.isFinite(b)?(a+b)/2:a))>.01){
        reset();end.value="";start.value=time(video.currentTime);
      }
    };
    scan.onclick=async()=>{
      if(!video.paused)follow();
      video.pause(); reset(); const ticket=serial; scan.disabled=true; status.textContent="Анализируем фрагмент…";
      try {
        const chosen=target.value==="all"?rows:target.value===""?[]:[rows[Number(target.value)]];
        const answer=await inspect(project,videos[Number(src.value)],mode.value,start.valueAsNumber,
          end.value===""?null:end.valueAsNumber,chosen);
        if(!d.open||ticket!==serial)return;
        status.textContent=description(answer.detail,answer.touched?.length);
        if(!chosen.length)status.textContent+="\nВыберите клип и повторите распознавание для применения.";
        pending=answer; apply.disabled=!answer.project || answer.detail.transition?.kind==="cut";
      } catch(error) {
        if(ticket===serial)status.textContent=error.message;
      } finally { scan.disabled=false; }
    };
    apply.onclick=()=>{
      if (!pending?.project || snapshot()!==initial) {reset();status.textContent="Монтаж изменился. Откройте инструмент заново.";return;}
      const id=pending.touched[0];
      edit(()=>{project=pending.project;selected=id;position=current().at;});
      d.close(); toast("Стиль применён · ⌘Z для отмены");
    };
    targets();load();
  }

  function seconds(value) {
    const parts=value.replace(",",".").split(":").map(Number);
    return parts.length===2 ? parts[0]*60+parts[1] : parts[0];
  }

  window.reelReferencePlan = async ({project:data, selected:id, position:at, range, text}) => {
    const command=text.toLowerCase();
    if (!/(?:стил|оформлен|переход|шрифт|transition|style|font)/u.test(command)) return null;
    const source=command.match(/(?:файл[а-я]*|референс[а-я]*|file|reference)\s*#?\s*(\d+)/u);
    if (!source) return null;
    const stamp=command.slice(source.index+source[0].length).match(
      /(?:с|на|at|from)\s*(\d+(?::\d+)?(?:[.,]\d+)?)(?:\s*(?:до|по|to|[-–])\s*(\d+(?::\d+)?(?:[.,]\d+)?))?/u);
    if(!stamp)throw Error("Укажите момент образца, например «Стиль файла 1 на 2,5 с».");
    const mode=/переход|transition/u.test(command)?"transition":"text";
    const list=candidates(data,mode,range);
    if(!list.length)throw Error(mode==="text"?"Добавьте титры на доступной дорожке.":"Нужны два соседних клипа на одной доступной дорожке.");
    const active=list.find(c=>c.id===id)||list.sort((a,b)=>Math.abs(a.at-at)-Math.abs(b.at-at))[0];
    const rows=/(?:все[хм]?|\ball\b)/u.test(command)?list:[active];
    const answer=await inspect(data,assets[Number(source[1])-1],mode,seconds(stamp[1]),stamp[2]?seconds(stamp[2]):null,rows);
    if(answer.detail.transition?.kind==="cut")throw Error("Образец содержит прямую склейку. Такой переход уже есть.");
    return {data:answer.project,active:active.id,focus:active.at,description:description(answer.detail,answer.touched.length)};
  };
  document.addEventListener("reel:chat-open",({detail:{dialog,prompt}})=>{
    const ideas=dialog.querySelector(".chatIdeas"), index=assets.findIndex(a=>a.kind==="video");
    if(!ideas||index===-1)return;
    const chip=document.createElement("button");
    chip.textContent="Стиль референса";
    chip.onclick=()=>{prompt.value="Возьми стиль файла "+(index+1)+" на 0 с";prompt.focus();};
    ideas.append(chip);
  });
  registerTool({id:"references",group:"Монтаж",title:"Стиль фрагмента",run:open});
})();
