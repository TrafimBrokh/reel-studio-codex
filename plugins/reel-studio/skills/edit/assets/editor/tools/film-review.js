"use strict";
(() => {
  const title="Проверка ролика";
  const stages={render:"Экспорт текущего монтажа",quality:"Анализ кадров и титров",director:"Разбор ритма и композиции",
    faces:"Проверка лиц и текста",vision:"Разбор сцен в Ollama",gemini:"Отправка MP4 и разбор в Google Gemini",
    opening:"Разбор первых восьми секунд",frames:"Подготовка карты кадров",retention:"Сопоставление статистики",
    repair:"Исправление копии и повторный анализ",report:"Подготовка отчёта",done:"Готово"};
  const call=(action,params={})=>request("tool/film_review",{action,project,...params});
  const stamp=t=>clock(Math.max(0,Number(t)||0));
  const media=(url,label,file)=>`<a class="secondary" href="./${esc(url)}" download="${file}">${label}</a>`;
  const note=text=>`<p class="tool-note">${esc(text)}</p>`;
  const cue=(item,kind="")=>`<button class="fr-cue ${kind}" data-time="${Number(item.start)||0}"><b>${stamp(item.start)}</b><span>${esc(item.message)}</span></button>`;

  function openingMap(data,links) {
    if(!data)return "";
    return `<details class="fr-original">
      <summary>Первые секунды · кадров ${data.frames.length}</summary>
      ${data.observations.map(note).join("")}
      ${links.opening?`<img width="100%" alt="Первые секунды с шагом в четверть секунды" src="./${esc(links.opening)}">
        <div class="fr-download">${media(links.opening,"Начало JPG","opening.jpg")}</div>`:""}
      ${(links.restSheets||[]).map((id,i)=>`<details><summary>После восьмой секунды · лист ${i+1}</summary>
        <img loading="lazy" width="100%" alt="Продолжение ролика" src="./${esc(id)}"></details>`).join("")}
      ${data.review_requests.map(i=>cue({start:i.time_s,message:i.question})).join("")}
    </details>`;
  }

  function scriptNotes(rows,details) {
    if(!rows?.length)return "";
    return "<h3>Сценарий и кадры</h3>"+rows.map((row,index)=>{
      const text=details[index].message;
      if(row.start==null)return note(text+" · Без таймкода");
      return cue({start:row.start,message:text},
        row.evidence==="contradicts"||row.audio==="missing"||row.cognitiveLoad==="overloaded"?"fr-error":"");
    }).join("");
  }

  function geminiNotes(review,details){
    if(!review)return "";
    const category={opening:"Начало",story:"Сюжет",cutaway:"Перебивки",pace:"Темп",legibility:"Читаемость",sync:"Синхронизация",audio:"Звук"};
    const priority={high:"Высокий",medium:"Средний",low:"Низкий"};
    const notes=review.notes.map(n=>{
      const meta=[category[n.category]||"Монтаж",(priority[n.priority]||"Обычный")+" приоритет"].join(" · ");
      return cue({start:n.start,message:meta+" — "+n.issue+" "+n.suggestion},n.priority==="high"?"fr-error":"");
    });
    return `<section class="fr-tab fr-original" hidden>
      <h3>${review.hasAudio?"Видео со звуком":"Видео без аудиодорожки"}</h3>
      ${note(review.summary)}
      ${note(review.model+" · Рекомендации к оригиналу. Проверьте их перед ручной правкой.")}
      ${notes.join("")||note("Нет замечаний с таймкодами.")}
      ${scriptNotes(review.coverage,details)}
    </section>`;
  }

  function frameMap(frames,links){
    if(!frames||!links.sheet)return "";
    return `<details class="fr-original">
      <summary>Карта кадров · ${frames.frames.length}</summary>
      <img width="100%" alt="Кадры с таймкодами" src="./${esc(links.sheet)}">
      <div class="fr-download">${media(links.sheet,"Карта JPG","contact-sheet.jpg")}
        ${links.notes?media(links.notes,"Лист проверки MD","review.md"):""}</div>
      ${frames.hasAudio?"<h3>Прослушайте оригинал</h3>":note("Звуковой дорожки нет.")}
      ${(frames.listening||[]).map(item=>cue({start:item.start,message:item.prompt})).join("")}
    </details>`;
  }

  function chart(values,max,cls,label,duration) {
    if(!values.length)return "";
    const points=values.map(([s,v])=>`${s/duration*600},${87-76*v/max}`).join(" ");
    return `<div class="fr-graph ${cls}"><strong>${esc(label)}</strong>
      <svg viewBox="0 0 600 92" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 10H600 M0 49H600 M0 86H600" fill="none" stroke="#363941" stroke-dasharray="4 5"/>
        <polyline points="${points}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>
      </svg><i></i><input aria-label="${esc(label)} · позиция видео" type="range" min="0" max="${duration}" value="0" step="0.01">
      <small><span>0:00</span><span>${stamp(duration)}</span></small></div>`;
  }

  function result(d,state) {
    const report=state.report, {quality,director,faces,retention,vision,gemini,repair}=report;
    const issues=[...quality.issues,...(faces?.issues||[]),...(vision?.issues||[])].sort((a,b)=>a.start-b.start);
    const links=state.links, m=director.summary, secs=quality.duration;
    const remaining=(repair?.after?.issues?.length||0)+(repair?.afterFaces?.issues?.length||0);
    const changes=repair?.changes||[], skipped=repair?.skipped||[];
    const values=director.segments.flatMap(s=>[[s.start,s.attention],[s.end,s.attention]]);
    const metrics=`<div class="fr-metrics"><span><b>${quality.samples}</b>Кадров проверено</span><span><b>${issues.length}</b>Замечаний</span><span><b>${changes.length}</b>Правок в копии</span></div>`;
    const viewer=`<section class="fr-view">
      <video playsinline controls preload="auto" src="./${esc(links.original)}"></video>
      ${links.fixed?'<div class="fr-switch"><button class="active">Оригинал</button><button>После правок</button></div>':""}
      <div class="fr-download">${media(links.original,"Исходный MP4","original.mp4")}${links.fixed?media(links.fixed,"Исправленный MP4","fixed.mp4"):""}</div>
      <div class="fr-download">${media(links.html,"Отчёт HTML","review.html")}${media(links.json,"JSON","review.json")}</div>
      </section>`;
    const body=d.querySelector(".tool-body");
    body.innerHTML=`${state.current?"":note("Монтаж изменился. Здесь показан предыдущий экспорт. Для правок запустите новую проверку.")}
      ${report.warnings.map(note).join("")}<div class="fr-grid">${viewer}<div>
      ${metrics}<nav class="fr-tabs"><button class="active">Проверка</button><button>Режиссёр</button><button>Удержание</button>
        ${gemini?`<button>Gemini · ${gemini.notes.length}</button>`:""}</nav>
      <section class="fr-tab">
        ${links.fixed?`<h3>Исправленная копия</h3>${changes.map(i=>cue(i,"fr-ok")).join("")}
          ${note("После повторной проверки замечаний по кадрам и проверенным лицам — "+remaining+". Посмотрите копию перед применением.")}
          ${state.current?'<button class="primary fr-apply">Применить к монтажу</button>':""}`:""}
        ${skipped.map(i=>cue(i,"")).join("")}
        <h3>Исходный ролик</h3>
        ${issues.length?issues.map(i=>cue(i,i.severity==="error"?"fr-error":"")).join(""):note("На проверенных кадрах замечаний нет. Просмотрите ролик перед публикацией.")}
        ${!repair&&issues.length&&state.current?note("Для автоматических правок выберите «Новая проверка» и включите создание исправленной копии."):""}
        ${quality.summary.truncated?note("Часть повторяющихся замечаний скрыта."):""}
        ${vision?note(vision.summary):""}
        ${openingMap(report.opening,links)}
        ${frameMap(report.frames,links)}
      </section>
      <section class="fr-tab" hidden>
        ${chart(values,100,"","Индекс внимания · 0–100",secs)}
        ${note("Оценка по звуку, движению и склейкам. Статистика зрителей доступна отдельно.")}
        <div class="fr-detail"></div>
        <h3>Начало и темп</h3>${note(m.hook)}${note(m.pace)}
        <h3>Эмоциональная дуга и композиция</h3>${note(m.arc)}${note(m.focus)}
        ${vision?(vision.beats||[]).map(b=>cue({...b,message:[b.emotion,b.composition,b.suggestion].join(" · ")})).join(""):""}
        <h3>Предложения</h3>${director.recommendations.map(i=>cue(i)).join("")||note("Нет дополнительных рекомендаций.")}
      </section>
      <section class="fr-tab" hidden>
        ${retention?chart(retention.points.map(p=>[p.time,p.percent]),Math.max(100,retention.summary.maxPercent),"fr-measured","Удержание из CSV · %",secs)
          +note("Замеров — "+retention.points.length+". Максимум — "+retention.summary.maxPercent+"%.")
          +retention.warnings.map(note).join("")+retention.drops.map(i=>cue(i,"fr-error")).join("")
          +retention.peaks.map(i=>cue({...i,start:i.time},"fr-ok")).join("")
          :note("Для фактических показателей загрузите CSV со статистикой этого ролика при новой проверке. Поддерживаются столбцы seconds и retention_percent.")}
      </section>${geminiNotes(gemini,state.lineNotes)}</div></div>
      <div class="tool-actions"><small>exports/${esc(state.folder)}</small><button class="secondary fr-again">Новая проверка</button></div>`;
    const player=body.querySelector("video"),tabButtons=body.querySelectorAll(".fr-tabs button");
    tabButtons.forEach((b,i)=>b.onclick=()=>{
      tabButtons.forEach(item=>item.classList.toggle("active",item===b));
      body.querySelectorAll(".fr-tab").forEach((tab,k)=>tab.hidden=k!==i);
    });
    const graphs=body.querySelectorAll(".fr-graph"),detail=body.querySelector(".fr-detail");
    function update(){
      const t=player.currentTime;
      graphs.forEach(g=>{g.querySelector("i").style.left=100*t/secs+"%";g.querySelector("input").value=t;});
      const s=director.segments.find(seg=>t>=seg.start&&t<seg.end)||director.segments[director.segments.length-1];
      if(s)detail.textContent=stamp(t)+" · Внимание "+s.attention+" · Энергия "+s.energy+"\n"+s.emotion+" · "+s.composition;
    }
    player.ontimeupdate=update;update();
    graphs.forEach(g=>g.querySelector("input").oninput=e=>{player.currentTime=+e.target.value;update();});
    const modes=body.querySelectorAll(".fr-switch button");
    body.querySelectorAll("[data-time]").forEach(b=>b.onclick=()=>{
      const seek=()=>{player.currentTime=Math.min(+b.dataset.time,Math.max(0,secs-.01));update();};
      player.pause();
      if(b.closest(".fr-original")&&modes[1]?.classList.contains("active")){
        modes[0].click();
        player.onloadedmetadata=seek;
      }else seek();
    });
    modes.forEach((b,i)=>b.onclick=()=>{
      if(b.classList.contains("active"))return;
      const t=player.currentTime;
      player.pause();player.src="./"+(i?links.fixed:links.original);
      player.onloadedmetadata=()=>{player.currentTime=t;};
      modes.forEach(item=>item.classList.toggle("active",item===b));
    });
    const apply=body.querySelector(".fr-apply");
    if(apply)apply.onclick=async()=>{
      apply.disabled=true;
      try{
        const before=snapshot(),answer=await call("apply",{id:state.id,locked:[...locked]});
        if(before!==snapshot())throw Error("Монтаж изменился. Проверьте проект ещё раз.");
        edit(()=>{project=answer.project;});d.close();toast("Исправления применены. Отменить можно через ⌘Z.");
      }catch(e){apply.disabled=false;toast(e.message,true);apply.insertAdjacentHTML("beforebegin",note(e.message));}
    };
    body.querySelector(".fr-again").onclick=()=>setup(d,state);
  }

  function setup(d,state){
    d.classList.remove("fr-wide");
    const body=d.querySelector(".tool-body");
    body.innerHTML=`${note(state.reuse?"Для локальной проверки используем последний полный экспорт.":"Для проверки сохраним новый MP4 текущего монтажа в папке exports. Проект останется без изменений.")}
      <div class="fr-options">
        <label><input type="checkbox" class="fr-fix" checked> Создать исправленную копию</label>
        ${note("Если найдены обрезанные титры, наложения или короткие пропуски до трёх кадров, редактор попробует их исправить и проверит результат. Это может открыть ранее обрезанные кадры.")}
        <label><input type="checkbox" class="fr-faces" ${state.faces?"checked":"disabled"}> Проверить лица и текст через Apple Vision</label>
        <label><input type="checkbox" class="fr-frames" checked> Собрать карту кадров и лист проверки на Mac</label>
        <label><input type="checkbox" class="fr-opening" checked> Проверить на Mac · первые 8 секунд по 4 кадра/с, далее до 1 кадра/с</label>
        <label><input type="checkbox" class="fr-vision" ${state.model?"":"disabled"}> Разобрать кадры в локальной модели Ollama</label>
        ${note(state.model?"Модель получит выборку кадров для рекомендаций.":"Чтобы включить Ollama, задайте REEL_REVIEW_MODEL перед запуском.")}
        <label><input type="checkbox" class="fr-gemini" autocomplete="off" ${state.geminiReady?"":"disabled"}> Разобрать весь ролик в Google Gemini</label>
        ${note(state.geminiReady?"После подтверждения редактор отправит в Google новый полный MP4 со звуком. Возможна плата за API.":"Откройте Connect-Gemini.command для подключения через Связку ключей или задайте GEMINI_API_KEY перед запуском. Пока видео остаётся на Mac.")}
        <div class="fr-lines" hidden>
          <label><input type="checkbox" class="fr-share" autocomplete="off"> Также отправить в Google текст реплик и сверить с кадрами</label>
          <div class="fr-script" hidden>
            <label>Только речь · до 40 строк<input class="fr-spoken" type="file" accept=".txt,.md,text/plain,text/markdown"></label>
            ${note("Выберите spoken.txt без личных заметок. Содержимое уйдёт в Google с видео.")}
          </div>
        </div>
        <label>Удержание аудитории · CSV до 2 МиБ, необязательно<input class="fr-file" type="file" accept=".csv,text/csv"></label>
      </div>
      <div role="alert"></div><div class="tool-actions"><button class="primary fr-start">Проверить ролик</button></div>`;
    const start=body.querySelector(".fr-start"),gemini=body.querySelector(".fr-gemini");
    const share=body.querySelector(".fr-share"), file=body.querySelector(".fr-spoken");
    gemini.checked=share.checked=false;
    share.onchange=()=>{
      body.querySelector(".fr-script").hidden=!share.checked;
      if(!share.checked)file.value="";
    };
    gemini.onchange=()=>{
      body.querySelector(".fr-lines").hidden=!gemini.checked;
      if(!gemini.checked){share.checked=false;share.onchange();}
      start.textContent=gemini.checked?"Продолжить с Gemini…":"Проверить ролик";
    };
    start.onclick=async()=>{
      start.disabled=true;
      try{
        const before=snapshot(),cloud=gemini.checked;
        const f=body.querySelector(".fr-file").files[0];
        if(f&&f.size>2*1024**2)throw Error("Выберите CSV до 2 МиБ.");
        const params={locked:[...locked]};
        for(const flag of ["faces","vision","fix","frames","opening"])params[flag]=body.querySelector(".fr-"+flag).checked;
        if(f)params.csv=await f.text();
        if(!d.open)return;
        if(cloud){
          const lines=share.checked?file.files[0]:null;
          const consent={};
          if(share.checked){
            if(!lines||lines.size>32768)throw Error("Выберите файл с репликами до 32 КиБ.");
            consent.scriptText=new TextDecoder("utf-8",{fatal:true}).decode(await lines.arrayBuffer());
            consent.allowScript=true;
          }
          if(!d.open)return;
          const approval=await call("prepareGemini",consent);
          if(!d.open)return;
          if(before!==snapshot()||share.checked!==Boolean(lines)||(lines&&file.files[0]!==lines))
            throw Error("Монтаж или сценарий изменился. Повторите проверку.");
          const name=String(project.name||"Без названия").replace(/\s+/g," ").slice(0,80);
          if(!gemini.checked||!window.confirm(
            `Отправить весь ролик «${name}» (${stamp(length())}) в Google Gemini?\n\n`+
            "Редактор заново соберёт MP4 текущего монтажа и передаст его вместе со звуком, включая речь. "+
            (lines?`Также будут отправлены реплики из файла «${lines.name}» (строк ${approval.lineCount}). `:"")+
            "Google может списать плату за API. Разрешение действует только на эту проверку."
          )){
            gemini.checked=false;gemini.onchange();start.disabled=false;return;
          }
          Object.assign(params,consent);
          params.gemini=true;
          params.geminiToken=approval.token;
        }
        draw(d,await call("start",params));
      }catch(e){start.disabled=false;body.querySelector("[role=alert]").textContent=e.message;}
    };
  }
  async function draw(d,status){
    if(!d.open)return;
    const body=d.querySelector(".tool-body");
    try{
      const state=status||await call("status");
      if(!d.open)return;
      if(state.state==="done"){d.classList.add("fr-wide");result(d,state);}
      else if(state.state==="running"){
        body.innerHTML=`<progress aria-label="Идёт проверка"></progress><h3>${esc(stages[state.stage]||"Проверяем ролик")}…</h3>${note("Можно закрыть окно. Проверка продолжится, пока работает сервер редактора.")}`;
        setTimeout(()=>draw(d),850);
      }else{
        setup(d,state);
        if(state.error)body.querySelector("[role=alert]").textContent=state.error;
      }
    }catch(e){body.textContent=e.message;}
  }
  function open(){
    if(!project.clips.length)throw Error("Сначала добавьте материал на таймлайн.");
    const d=toolDialog(title,"Подготовка…");d.classList.add("film-review");
    d.addEventListener("close",()=>d.querySelector("video")?.pause(),{once:true});
    draw(d);
  }
  registerTool({id:"film-review",group:"Проект",title,run:open});
  const button=document.createElement("button");
  button.className="secondary fr-header";button.textContent="Проверить";button.title=title;
  button.onclick=()=>{try{open();}catch(e){toast(e.message,true);}};
  $("download").after(button);
})();
