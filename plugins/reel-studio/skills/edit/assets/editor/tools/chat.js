(() => {
  "use strict";
  const history=[];
  const names={scale:"Масштаб",x:"X",y:"Y",rotation:"Поворот",opacity:"Непрозрачность",
    volume:"Громкость",speed:"Скорость",effect:"Эффект",color:"Цвет",text:"Текст",fontSize:"Размер текста"};
  const labels={title:"Добавить титр",split:"Разрезать по курсору",mute:"Выключить звук",
    marker:"Поставить маркер",delete:"Удалить фрагмент без сдвига",seek:"Перейти на секунду"};
  const anchorKey=()=>JSON.stringify([snapshot(),selected,position,getRange(),Array.from(locked)]);
  const describe=a=>a.op==="set"?names[a.field]+" → "+a.value:[labels[a.op],a.text??a.at].filter(v=>v!=null).join(" · ");

  function planChanges(actions){
    const data=structuredClone(project), span=getRange(), fps=data.fps;
    let active=selected, target=data.clips.find(c=>c.id===selected), focus=position;
    const changing=actions.some(a=>["set","delete","mute"].includes(a.op));
    let segment=target;
    if(changing||actions.some(a=>a.op==="split")){
      if(!target||locked.has(target.track))throw Error("Выберите клип на незаблокированной дорожке.");
      const index=data.clips.indexOf(target);
      if(actions[0].op==="split"){
        const t=clipTime(target);
        if(t<=0||t>=target.duration)throw Error("Поместите курсор внутри клипа.");
        const left=trim(target,0,t),right=trim(target,t,target.duration);
        left.fadeOut=0;right.fadeIn=0;right.id=uid();
        data.clips.splice(index,1,left,right);active=right.id;
      }else if(span){
        const from=Math.max(0,snapTime(span.start-target.at));
        const to=Math.min(target.duration,snapTime(span.end-target.at));
        if(to-from<.5/fps)throw Error("Отрезок не пересекает клип.");
        const pieces=[];
        if(from>.5/fps)pieces.push({...trim(target,0,from),id:uid(),fadeOut:0});
        segment=trim(target,from,to);
        if(pieces.length)segment.fadeIn=0;
        pieces.push(segment);
        if(target.duration-to>.5/fps){
          segment.fadeOut=0;
          pieces.push({...trim(target,to,target.duration),id:uid(),fadeIn:0});
        }
        data.clips.splice(index,1,...pieces);
      }
    }
    for(const a of actions){
      if(a.op==="set"||a.op==="mute"){
        const field=a.op==="mute"?"volume":a.field, value=a.op==="mute"?0:a.value;
        if(!Object.hasOwn(names,field))throw Error("Настройка недоступна.");
        if(field==="speed"){
          const prev=segment.duration;
          const duration=snapTime(prev*(segment.speed||1)/value);
          if(duration<=0)throw Error("Слишком короткий клип.");
          const delta=duration-prev;
          for(const c of data.clips)if(c!==segment&&c.track===segment.track&&c.at>=segment.at+prev-.01/fps)c.at=snapTime(c.at+delta);
          for(const k of segment.keyframes||[])k.t=k.t*duration/prev;
          segment.duration=duration;
        }
        segment[field]=value;
        for(const k of segment.keyframes||[])delete k[field];
        if(segment.keyframes)segment.keyframes=segment.keyframes.filter(k=>Object.keys(k).length>1);
        focus=clamp(position,segment.at,segment.at+segment.duration-1/fps);
      }else if(a.op==="marker"){
        (data.markers??=[]).push({at:snapTime(position),label:a.text});
      }else if(a.op==="title"){
        let track=data.clips.reduce((max,c)=>Math.max(max,c.track),-1)+1;
        while(locked.has(track))track++;
        if(track>31)throw Error("Нет свободной верхней дорожки.");
        const at=span?.start??snapTime(position), duration=span?span.end-at:Math.min(3,Math.max(0,length()-at))||3;
        active=uid();focus=at;
        data.clips.push({kind:"text",text:a.text,at,duration,track,id:active,y:.25,fontSize:Math.max(16,Math.round(project.width*.065))});
      }else if(a.op==="delete"){
        data.clips.splice(data.clips.indexOf(segment),1);active=null;focus=segment.at;
      }else if(a.op==="seek")focus=a.at;
      else if(a.op!=="split")throw Error("Неизвестная операция.");
    }
    return {data,active,focus};
  }
  function capture(){
    const src=$("canvas"), out=document.createElement("canvas");
    const scale=Math.min(1,640/Math.max(src.width,src.height));
    out.width=Math.round(src.width*scale);out.height=Math.round(src.height*scale);
    out.getContext("2d").drawImage(src,0,0,out.width,out.height);
    return out.toDataURL("image/jpeg",.85);
  }
  function chat(){
    pause();
    const span=getRange();
    const d=toolDialog("Чат монтажа",`
      <div class="chatContext">
        <img alt="Кадр под курсором">
        <div><b></b><small></small>
        <label><input type="checkbox"> Передать кадр локальной модели</label></div>
      </div>
      <div class="chatHistory" aria-live="polite"></div>
      <div class="chatIdeas"><button>Что выделено?</button><button>Приблизь на 20%</button><button>Разрежь здесь</button></div>
      <textarea maxlength="1200" aria-label="Запрос" placeholder="Например, сделай тише или добавь титр «Старт»"></textarea>
      <div class="tool-actions"><button class="clearChat">Очистить</button><button class="primary askChat">Отправить</button></div>`);
    const el=q=>d.querySelector(q), box=el(".chatHistory"), prompt=el("textarea"), ask=el(".askChat");
    const key=anchorKey(), image=capture();
    el(".chatContext img").src=image;
    el(".chatContext b").textContent=current()?title(current()):"Без выделения";
    el(".chatContext small").textContent="Курсор "+clock(position)+(span?"  ·  Отрезок "+clock(span.start)+" – "+clock(span.end):"");
    const post=(who,text,keep=true)=>{
      const p=document.createElement("p");p.className=who;p.textContent=text;box.append(p);
      if(keep){history.push([who,text]);if(history.length>20)history.shift();}
      box.scrollTop=box.scrollHeight;
    };
    for(const [role,text] of history)post(role,text,false);
    let review;
    el(".clearChat").onclick=()=>{history.length=0;box.replaceChildren();review?.remove();};
    el(".clearChat").disabled=false;
    const ensureFresh=()=>{if(key!==anchorKey())throw Error("Монтаж или выделение изменилось. Откройте чат ещё раз.");};
    ask.onclick=async()=>{
      const text=prompt.value.trim();
      if(!text||ask.disabled)return;
      review?.remove();ask.disabled=true;el(".clearChat").disabled=true;ask.textContent="Думаю…";
      prompt.value="";
      try{
        ensureFresh();
        const sentences=history.slice(-6).map(pair=>pair.join(" · "));
        post("human",text);
        const plan=await request("tool/chat",{project,position,selected,range:span,prompt:text,sentences,
          frame:el("input").checked?image:undefined});
        if(!d.open)return;
        ensureFresh();post("reply",plan.message);
        if(plan.actions.length){
          const {data,active,focus}=planChanges(plan.actions);
          review=document.createElement("section");review.className="chatReview";
          const p=document.createElement("p");p.textContent=plan.actions.map(describe).join("\n");
          if(plan.actions.some(a=>a.field==="speed"))p.textContent+="\nСдвинутся последующие клипы этой дорожки.";
          const approve=document.createElement("button");approve.className="primary";approve.textContent="Применить";
          approve.onclick=async()=>{
            approve.disabled=true;ask.disabled=true;
            try{
              ensureFresh();
              await request("validate",data);
              if(!d.open)return;
              ensureFresh();edit(()=>{project=data;selected=active;position=focus;});
              history.push(["reply","Правка применена."]);d.close();toast("Готово · ⌘Z для отмены");
            }catch(err){post("reply",err.message);approve.disabled=false;}
            finally{ask.disabled=false;}
          };
          review.append(p,approve);box.append(review);box.scrollTop=box.scrollHeight;
        }
      }catch(err){post("reply",err.message);}
      finally{ask.disabled=false;el(".clearChat").disabled=false;ask.textContent="Отправить";prompt.focus();}
    };
    prompt.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();ask.click();}};
    for(const b of d.querySelectorAll(".chatIdeas button"))b.onclick=()=>{prompt.value=b.textContent;prompt.focus();};
    prompt.focus();
  }
  const launcher=document.createElement("button");
  launcher.id="chatTool";launcher.className="active";launcher.title="Чат монтажа";
  launcher.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 18H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-9l-6 4zM7 9h10M7 13h6"/></svg><span>Чат</span>';
  launcher.onclick=chat;$("allTools").before(launcher);
})();
