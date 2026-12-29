(() => {
  "use strict";
  const history=[];
  const names={scale:"Масштаб",x:"X",y:"Y",rotation:"Поворот",opacity:"Непрозрачность",
    volume:"Громкость",speed:"Скорость",effect:"Эффект",color:"Цвет",text:"Текст",fontSize:"Размер текста"};
  const labels={title:"Добавить титр",split:"Разрезать по курсору",mute:"Выключить звук",
    marker:"Поставить маркер",delete:"Удалить фрагмент без сдвига",seek:"Перейти на секунду"};
  const anchorKey=()=>JSON.stringify([snapshot(),selected,position,getRange(),Array.from(locked)]);
  function describe(a){
    const refs=a.clips?"#"+a.clips.join(", #")+" · ":"";
    const channel=a.track?" · дорожка "+a.track:"";
    switch(a.op){
      case "set":return refs+names[a.field]+" → "+a.value;
      case "move":return refs+"Начало группы → "+a.at+" с";
      case "shift":return refs+"Сдвиг на "+a.by+" с";
      case "track":return refs+"Перенести"+channel;
      case "swap":return "Поменять дорожки "+a.first+" и "+a.second+" вместе с настройками";
      case "trim":return refs+"Оставить от "+a.start+" до "+a.end+" с от начала каждого клипа";
      case "reorder":return "Новый порядок · "+a.clips.join(" → ");
      case "add":return "Добавить "+(a.source==="scene"?"сцену ":"файл ")+a.index+" · "+
        a.media.path.split("/").pop()+" · "+a.at+" с · длительность "+pretty(a.media.duration)+" с"+(channel||" · новая дорожка");
      default:return refs+[labels[a.op],a.text??a.at].filter(v=>v!=null).join(" · ");
    }
  }

  function planChanges(actions,selection){
    const data=structuredClone(project), span=getRange(), fps=data.fps||30;
    const refs=data.clips.map(c=>c.id), chosen=selection??[refs.indexOf(selected)+1];
    let active=chosen.length?refs[chosen[0]-1]:null, focus=position;
    const checkTrack=track=>{
      if(!Number.isInteger(track)||track<0||track>31||locked.has(track))throw Error("Дорожка заблокирована или недоступна.");
    };
    const next=()=>{
      let track=data.clips.reduce((max,c)=>Math.max(max,c.track),-1)+1;
      while(locked.has(track))track++;
      checkTrack(track);return track;
    };
    const targets=a=>(a.clips??chosen).map(n=>{
      const c=data.clips.find(row=>row.id===refs[n-1]);
      if(!c)throw Error("Нужен клип из текущего монтажа.");
      checkTrack(c.track);return c;
    });
    const isolated=new Set();
    function isolate(c){
      if(!span||isolated.has(c.id))return c;
      const from=Math.max(0,snapTime(span.start-c.at));
      const to=Math.min(c.duration,snapTime(span.end-c.at));
      if(to-from<.5/fps)throw Error("Отрезок не пересекает один из клипов.");
      const pieces=[],segment=trim(c,from,to);
      if(from>.5/fps){
        pieces.push({...trim(c,0,from),id:uid(),fadeOut:0});segment.fadeIn=0;
      }
      pieces.push(segment);
      if(c.duration-to>.5/fps){
        segment.fadeOut=0;
        pieces.push({...trim(c,to,c.duration),id:uid(),fadeIn:0});
      }
      data.clips.splice(data.clips.indexOf(c),1,...pieces);isolated.add(c.id);
      return segment;
    }
    function reposition(a,list){
      const start=Math.min(...list.map(c=>c.at));
      if(a.op==="reorder"){
        const track=list[0].track;
        const row=data.clips.filter(c=>c.track===track).sort((a,b)=>a.at-b.at);
        const first=row.findIndex(c=>list.includes(c)), slots=row.slice(first,first+list.length);
        if(slots.length!==list.length||slots.some(c=>!list.includes(c)))throw Error("Выберите соседние клипы одной дорожки.");
        const gaps=slots.slice(1).map((c,i)=>snapTime(c.at-slots[i].at-slots[i].duration));
        if(gaps.some(t=>t<0))throw Error("Нельзя переставлять перекрывающиеся клипы.");
        let time=start;
        list.forEach((c,i)=>{c.at=time;time=snapTime(time+c.duration+(gaps[i]||0));});
      }else{
        const delta=a.op==="move"?a.at-start:a.by;
        for(const c of list){
          if(a.op==="track"){checkTrack(a.track-1);c.track=a.track-1;}
          else c.at=snapTime(c.at+delta);
          if(c.at<0||c.at>86400)throw Error("Позиция выходит за пределы таймлайна.");
        }
      }
      active=list[0].id;focus=list[0].at;
    }
    // Resolve ranges before a speed edit ripples through the track.
    if(span)for(const a of actions)if(["set","mute","delete"].includes(a.op))targets(a).forEach(isolate);
    for(const a of actions){
      if(a.op==="marker"){
        (data.markers??=[]).push({at:snapTime(position),label:a.text});
      }else if(a.op==="title"){
        const at=span?.start??snapTime(position), duration=span?span.end-at:Math.min(3,Math.max(0,length()-at))||3;
        active=uid();focus=at;
        data.clips.push({kind:"text",text:a.text,at,duration,track:next(),id:active,y:.25,fontSize:Math.max(16,Math.round(project.width*.065))});
      }else if(a.op==="add"){
        const track=a.track?a.track-1:next();
        checkTrack(track);
        if(a.source==="asset"&&assets[a.index-1]?.path!==a.media.path)throw Error("Медиатека изменилась, повторите запрос.");
        if(!assets.some(item=>item.path===a.media.path&&item.kind===a.media.kind))throw Error("Обновите медиатеку и повторите.");
        active=uid();focus=snapTime(a.at);
        data.clips.push({...a.media,track,id:active,at:focus});
      }else if(a.op==="swap"){
        const i=a.first-1,j=a.second-1;
        checkTrack(i);checkTrack(j);
        for(const c of data.clips)if(c.track===i)c.track=j;else if(c.track===j)c.track=i;
        if(data.trackSettings){
          const states=data.trackSettings;
          [states[i],states[j]]=[states[j],states[i]];
          if(!states[i])delete states[i];
          if(!states[j])delete states[j];
        }
      }else if(["move","shift","track","reorder"].includes(a.op)){
        reposition(a,targets(a));
      }else if(a.op==="seek")focus=a.at;
      else for(const c of targets(a)){
        active=c.id;
        if(a.op==="split"){
          const t=clipTime(c);
          if(t<=0||t>=c.duration)throw Error("Поместите курсор внутри клипа.");
          const left=trim(c,0,t),right=trim(c,t,c.duration);
          left.fadeOut=0;right.fadeIn=0;right.id=uid();
          data.clips.splice(data.clips.indexOf(c),1,left,right);active=right.id;
        }else if(a.op==="trim"){
          const start=snapTime(a.start),end=Math.min(c.duration,snapTime(a.end));
          if(start<0||end-start<.5/fps||snapTime(a.end)>snapTime(c.duration))throw Error("Проверьте границы обрезки.");
          Object.assign(c,trim(c,start,end));focus=c.at;
        }else if(a.op==="set"||a.op==="mute"){
          const field=a.op==="mute"?"volume":a.field, value=a.op==="mute"?0:a.value;
          if(!Object.hasOwn(names,field))throw Error("Настройка недоступна.");
          if(field==="speed"){
            const prev=c.duration;
            const duration=snapTime(prev*(c.speed||1)/value);
            if(duration<=0)throw Error("Слишком короткий клип.");
            for(const other of data.clips)if(other!==c&&other.track===c.track&&other.at>=c.at+prev-.01/fps)
              other.at=snapTime(other.at+duration-prev);
            for(const k of c.keyframes||[])k.t=k.t*duration/prev;
            c.duration=duration;
          }
          c[field]=value;
          for(const k of c.keyframes||[])delete k[field];
          if(c.keyframes)c.keyframes=c.keyframes.filter(k=>Object.keys(k).length>1);
          focus=clamp(position,c.at,c.at+c.duration-1/fps);
        }else if(a.op==="delete"){
          data.clips.splice(data.clips.indexOf(c),1);active=null;focus=c.at;
        }else throw Error("Неизвестная операция.");
      }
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
      <details><summary class="chatSelection"></summary>
        <div class="chatClips tool-note"></div>
        <small>Например, «выбери 1,3», «сдвинь на 1с», «обрежь с 0 до 2», «порядок 3,2,1».</small>
      </details>
      <details><summary>Файлы · ${assets.length} · Сцены · ${scenes.length}</summary>
        <div class="chatAssets tool-actions"></div>
        <small>«Найди в речи привет» или «найди море», затем «добавь сцену 2 на 1с».</small>
      </details>
      <div class="chatHistory" aria-live="polite"></div>
      <div class="chatIdeas"><button>Что выделено?</button><button>Приблизь на 20%</button><button>Разрежь здесь</button><button>Таймлайн</button><button>Найди в речи</button></div>
      <textarea maxlength="1200" aria-label="Запрос" placeholder="Например, сделай тише или добавь титр «Старт»"></textarea>
      <div class="tool-actions"><button class="clearChat">Очистить</button><button class="primary askChat">Отправить</button></div>`);
    const el=q=>d.querySelector(q), box=el(".chatHistory"), prompt=el("textarea"), ask=el(".askChat");
    const key=anchorKey(), image=capture();
    el(".chatContext img").src=image;
    el(".chatContext small").textContent="Курсор "+clock(position)+(span?"  ·  Отрезок "+clock(span.start)+" – "+clock(span.end):"");
    const post=(who,text,keep=true)=>{
      const p=document.createElement("p");p.className=who;p.textContent=text;box.append(p);
      if(keep){history.push([who,text]);if(history.length>20)history.shift();}
      box.scrollTop=box.scrollHeight;
      return p;
    };
    for(const [role,text] of history)post(role,text,false);
    const checks=project.clips.map((clip,i)=>{
      const row=document.createElement("label"), input=document.createElement("input");
      input.type="checkbox";input.checked=clip.id===selected;
      row.append(input,document.createTextNode(" #"+(i+1)+" · "+clock(clip.at)+" · Д"+(clip.track+1)+
        (locked.has(clip.track)?" 🔒 ":" · ")+title(clip).slice(0,40)));
      el(".chatClips").append(row,document.createElement("br"));return input;
    });
    const selection=()=>checks.flatMap((c,i)=>c.checked?[i+1]:[]);
    const summary=()=>{
      const ids=selection();
      el(".chatSelection").textContent="Клипы · выбрано "+ids.length+" из "+checks.length;
      el(".chatContext b").textContent=ids.length===1?title(project.clips[ids[0]-1]):
        ids.length?"#"+ids.join(", #"):"Без выделения";
    };
    summary();
    assets.forEach((a,i)=>{
      const b=document.createElement("button");
      b.textContent="#"+(i+1)+" · "+a.name;
      b.onclick=()=>{prompt.value="Добавь файл "+(i+1);prompt.focus();};
      el(".chatAssets").append(b);
    });
    let review,ticket=0,pending=null;
    const busy=()=>ask.disabled;
    const setBusy=value=>{
      ask.disabled=value;el(".clearChat").disabled=value;ask.textContent=value?"Думаю…":"Отправить";
      document.dispatchEvent(new CustomEvent("reel:chat-busy",{detail:{dialog:d,busy:value}}));
    };
    const lastPrompt=()=>[...history].reverse().find(pair=>pair[0]==="human")?.[1]||"";
    const cancelPending=()=>{
      ticket++;
      if(pending){
        const start=history.indexOf(pending.entry);
        if(start>=0)history.splice(start);
        while(pending.node.nextSibling)pending.node.nextSibling.remove();
        pending.node.remove();pending=null;
      }
      review?.remove();review=null;
      setBusy(false);
    };
    el(".clearChat").onclick=()=>{history.length=0;box.replaceChildren();cancelPending();};
    el(".chatClips").onchange=()=>{cancelPending();summary();};
    const ensureFresh=()=>{if(key!==anchorKey())throw Error("Монтаж или выделение изменилось. Откройте чат ещё раз.");};
    async function send(input){
      const text=input.trim();
      if(!text||!d.open)return;
      if(pending)cancelPending();
      const id=++ticket, ids=selection(), activeId=project.clips[ids[0]-1]?.id??null;
      const live=()=>d.open&&ticket===id;
      prompt.value="";
      try{
        ensureFresh();
        const sentences=history.slice(-6).map(pair=>pair.join(" · "));
        const node=post("human",text);pending={entry:history.at(-1),node};setBusy(true);
        let proposal;
        const lookup=/^(?:найди|поиск|find|search|выбери|выдели|select)\s/iu.test(text);
        for(const hook of lookup?[]:[window.reelMotionPlan,window.reelReferencePlan]){
          if(typeof hook!=="function")continue;
          proposal=await hook({project:structuredClone(project),selected:activeId,position,range:span,text});
          if(!live())return;
          if(proposal)break;
        }
        if(!proposal){
          const plan=await request("tool/chat",{project,position,selected:activeId,selection:ids,range:span,
            prompt:text,sentences,frame:el(".chatContext input").checked?image:undefined});
          if(!live())return;
          ensureFresh();post("reply",plan.message);
          if(plan.selection){
            checks.forEach((c,i)=>{c.checked=plan.selection.includes(i+1);});summary();
          }
          if(!plan.actions.length){pending=null;return;}
          proposal=planChanges(plan.actions,ids);
          proposal.description=plan.actions.map(a=>{
            const target=["set","mute","delete","split"].includes(a.op)&&!a.clips?{...a,clips:ids}:a;
            return describe(target);
          }).join("\n");
          if(plan.actions.some(a=>a.field==="speed"))proposal.description+="\nСдвинутся последующие клипы этой дорожки.";
          if(plan.actions.some(a=>["add","move","shift","track"].includes(a.op)))
            proposal.description+="\nОстальные клипы не сдвигаются. Возможны наложения.";
        }
        ensureFresh();
        const {data,active,focus,description}=proposal;
        review=document.createElement("section");review.className="chatReview";
        const p=document.createElement("p");p.textContent=description;
        const approve=document.createElement("button");approve.className="primary";approve.textContent="Применить";
        approve.onclick=async()=>{
          if(!live()||busy())return;
          approve.disabled=true;setBusy(true);
          try{
            ensureFresh();
            await request("validate",data);
            if(!live())return;
            ensureFresh();edit(()=>{project=data;selected=active;position=focus;});
            pending=null;history.push(["reply","Правка применена."]);d.close();toast("Готово · ⌘Z для отмены");
          }catch(err){
            if(live()){post("reply",err.message);approve.disabled=false;}
          }finally{if(live())setBusy(false);}
        };
        review.append(p,approve);box.append(review);box.scrollTop=box.scrollHeight;
      }catch(err){
        if(live()){pending=null;post("reply",err.message);}
      }finally{if(live()){setBusy(false);prompt.focus();}}
    }
    ask.onclick=()=>send(prompt.value);
    prompt.onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();ask.click();}};
    for(const b of d.querySelectorAll(".chatIdeas button"))b.onclick=()=>{prompt.value=b.textContent;prompt.focus();};
    document.dispatchEvent(new CustomEvent("reel:chat-open",{detail:{dialog:d,prompt,ask,post,send,busy,lastPrompt,cancelPending}}));
    prompt.focus();
  }
  const launcher=document.createElement("button");
  launcher.id="chatTool";launcher.className="active";launcher.title="Чат монтажа";
  launcher.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 18H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-9l-6 4zM7 9h10M7 13h6"/></svg><span>Чат</span>';
  launcher.onclick=chat;$("allTools").before(launcher);
})();
