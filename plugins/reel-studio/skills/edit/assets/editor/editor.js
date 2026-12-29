"use strict";
const $=id=>document.getElementById(id);
const paths={
  flag:"M5 22V3h14l-3 5 3 5H5",
  history:"M3 12a9 9 0 1 1 3 6M3 5v7h7M12 7v5l3 2",
  undo:"M9 5 3 11l6 6M3 11h11a6 6 0 0 1 6 6v2",redo:"M15 5l6 6-6 6m6-6H10a6 6 0 0 0-6 6v2",
  save:"M4 3h12l5 5v13H3V3zM8 3v6h8V3M7 21v-8h10v8",export:"M12 15V3m-5 5 5-5 5 5M4 13v7h16v-7",
  upload:"M12 16V4M7 9l5-5 5 5M4 19h16",download:"M12 3v13m-5-5 5 5 5-5M4 20h16",
  search:"M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6",safe:"M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M7 7h10v10H7Z",
  full:"M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6",play:"M7 4 20 12 7 20Z",pause:"M6 5h4v14H6zM14 5h4v14h-4z",
  prev:"M5 5v14m14 0L8 12l11-7z",next:"M19 5v14M5 19l11-7L5 5z",
  volume:"M3 9h4l5-4v14l-5-4H3zM16 8a6 6 0 0 1 0 8M19 5a10 10 0 0 1 0 14",muted:"M3 9h4l5-4v14l-5-4H3zM16 9l6 6m0-6-6 6",
  settings:"M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z",
  text:"M4 8V4h16v4m-8-4v16m-4 0h8",layers:"M2 8l10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5",
  split:"M5 10a3 3 0 1 1 0-6 3 3 0 0 1 0 6Zm0 10a3 3 0 1 1 0-6 3 3 0 0 1 0 6ZM8 9l13 11M8 15 21 4",
  copy:"M8 8h13v13H8zM15 5V3H3v12h2",trash:"M4 6h16M9 6V3h6v3m-9 0 1 15h10l1-15m-8 4v7m4-7v7",
  magnet:"M3 4v10a9 9 0 0 0 18 0V4h-5v10a4 4 0 0 1-8 0V4ZM3 8h5m8 0h5",
  plus:"M12 5v14M5 12h14",minus:"M5 12h14",fit:"M3 5v14M21 5v14M6 12h12m-9-3-3 3 3 3m6-6 3 3-3 3",
  help:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM9.5 9a2.5 2.5 0 1 1 4 2l-1.5 1v1m0 3v.2",
  video:"M3 5h13v14H3zM16 10l5-3v10l-5-3z",image:"M3 4h18v16H3zM3 16l5-5 4 4 3-3 6 6M16 8h.1",
  audio:"M3 10v4m4-9v14m5-16v18m5-14v10m4-7v4",key:"M12 3l9 9-9 9-9-9z",
  close:"M6 6l12 12M6 18 18 6",lock:"M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3",open:"M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0"
};
function icon(name){
  return `<svg aria-hidden="true" viewBox="0 0 24 24" fill="${['play','pause'].includes(name)?'currentColor':'none'}" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]||paths.video}"/></svg>`;
}
document.querySelectorAll("[data-icon]").forEach(b=>b.insertAdjacentHTML("afterbegin",icon(b.dataset.icon)));
const clamp=(x,a,b)=>Math.max(a,Math.min(x,b));
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const uid=()=>"c"+crypto.getRandomValues(new Uint32Array(2)).join("");
const pad=n=>String(n).padStart(2,"0");
const pretty=(n,p=3)=>Number(n.toFixed(p));
const short=t=>pad(Math.floor(t/60))+":"+pad(Math.floor(t)%60);
const clock=t=>short(t)+"."+pad(Math.floor((t%1)*100+.00001));
const types={video:"Видео",image:"Изображение",audio:"Звук",text:"Текст"};
const base={x:.5,y:.5,scale:1,rotation:0,opacity:1,volume:1,strength:1,saturation:1,contrast:1,brightness:1,speed:1,offset:0,fadeIn:0,fadeOut:0,fontSize:64,color:"#ffffff",fit:"cover",mask:"none",effect:"none"};
const positionAxes=["x","y","scale","rotation","opacity"];
const axes=[...positionAxes,"volume","strength","saturation","contrast","brightness"];
const isPositionKey=k=>positionAxes.some(field=>k[field]!==undefined);
let project,assets=[],scenes=[],selected=null,position=0,playing=false,muted=false,anchor=0,lastDraw=0;
let saved="",saving=false,rendering=false,showScenes=false,extraTrack=0,pps=100,rail=112,snap=true;
const undo=[],redo=[],locked=new Set(),nodes=new Map();
const length=()=>project.clips.reduce((max,c)=>Math.max(max,c.at+c.duration),0);
const snapTime=t=>Math.round(t*project.fps)/project.fps;
const current=()=>project.clips.find(c=>c.id===selected);
const asset=c=>assets.find(a=>a.path===c.path);
const title=c=>c.kind==="text"?c.text:asset(c)?.name||c.path;
const topTrack=()=>project.clips.reduce((n,c)=>Math.max(n,c.track),0);
const movable=()=>current()&&!locked.has(current().track);
const snapshot=()=>JSON.stringify(project);
const historyEntry=()=>[snapshot(),selected];
let toastId;
function toast(msg,error=false) {
  clearTimeout(toastId);
  $("message").textContent=msg;$("message").hidden=false;$("message").classList.toggle("error",error);
  toastId=setTimeout(()=>$("message").hidden=true,error?8500:2800);
}
async function request(path,data,raw=false){
  const res=await fetch("./api/"+path,data===undefined?{}:{method:"POST",headers:{"Content-Type":raw?"application/octet-stream":"application/json"},body:raw?data:JSON.stringify(data)});
  const obj=await res.json();
  if(!res.ok)throw Error(obj.error||("HTTP "+res.status));
  return obj;
}
function buttons(){
  const dirty=snapshot()!==saved,c=current();
  $("saved").textContent=saving?"Сохранение…":dirty?"Есть изменения":"Сохранено";
  $("saved").classList.toggle("dirty",dirty);
  $("save").disabled=saving||!dirty;
  $("undo").disabled=!undo.length;$("redo").disabled=!redo.length;
  $("delete").disabled=!movable();$("duplicate").disabled=!c;
  $("render").disabled=!project.clips.length||rendering;
  $("split").disabled=!movable()||position-c.at<.5/project.fps||c.at+c.duration-position<.5/project.fps;
  $("addLayer").disabled=Math.max(topTrack(),extraTrack)>=31;
}
function commit(before){
  if(before[0]!==snapshot()){
    undo.push(before);if(undo.length>80)undo.shift();
    redo.length=0;$("download").hidden=true;
  }
  refresh();
}
function edit(fn){
  pause();
  const before=historyEntry();
  fn();
  commit(before);
}
function travel(from,to){
  if(!from.length)return;
  pause();to.push(historyEntry());
  for(const n of nodes.values())n.removeAttribute("src");nodes.clear();
  const [json,id]=from.pop();project=JSON.parse(json);selected=id;$("download").hidden=true;
  refresh();
}
function choose(id){
  selected=id;
  document.querySelectorAll(".clip").forEach(el=>el.classList.toggle("selected",el.dataset.id===id));
  buttons();inspector();
}
async function save(){
  if(!project||saving)return;
  saving=true;buttons();const json=snapshot();
  try{await request("save",project);saved=json;window.dispatchEvent(new CustomEvent("reel:saved",{detail:json}));toast("Проект сохранён");}
  catch(e){toast(e.message,true);}
  finally{saving=false;buttons();}
}
function exportState(state){
  rendering=state.state==="running";
  $("render").innerHTML=icon("export")+(rendering?Math.round((state.progress||0)*100)+"%":"Экспорт");
  if(rendering)setTimeout(poll,650);
  else if(state.state==="done"&&state.url){
    const target=new URL(state.url,location.href);
    if(target.origin===location.origin){$("download").href=target;$("download").download=state.filename||"Reel.mp4";$("download").hidden=false;}
    toast("Ролик готов");
  } else if(state.state==="error")toast(state.error||"Ошибка экспорта",true);
  buttons();
}
async function poll(){try{exportState(await request("status"));}catch(e){exportState({state:"error",error:e.message});}}
$("render").onclick=async()=>{
  pause();rendering=true;buttons();$("download").hidden=true;
  try{await request("render",project);exportState({state:"running"});}
  catch(e){exportState({state:"error",error:e.message});}
};
$("save").onclick=save;
const panel=$("historyPanel");
panel.querySelector("[data-icon=close]").onclick=()=>panel.close();
async function listVersions(){
  const target=$("snapshots");
  target.textContent="Загружаем…";
  try{
    const rows=await request("versions");
    target.textContent=rows.length?"":"Здесь появятся сохранённые версии.";
    for(const row of rows){
      const button=document.createElement("button");
      button.innerHTML="<span>"+esc(row.name)+"</span><small>"+esc(new Date(row.created).toLocaleString("ru"))+"</small>";
      button.title="Загрузить для просмотра. Можно отменить через ⌘Z";
      button.onclick=async()=>{
        try{
          const previous=await request("restore",{id:row.id});
          const known=new Set(assets.map(a=>a.path));
          if(previous.clips.some(c=>c.kind!=="text"&&!known.has(c.path))){
            const latest=await request("project");
            assets=latest.assets;
            library();
          }
          pause();for(const n of nodes.values())n.removeAttribute("src");nodes.clear();
          edit(()=>{project=previous;selected=null;position=0;});
          panel.close();toast("Версия загружена · ⌘S сохранить · ⌘Z отменить");
        }catch(e){target.textContent=e.message;}
      };
      target.append(button);
    }
  }catch(e){target.textContent=e.message;}
}
$("history").onclick=()=>{pause();panel.showModal();listVersions();};
$("snapshotForm").onsubmit=async e=>{
  e.preventDefault();
  const field=e.target.querySelector("input");
  if(!field.value.trim()||saving)return;
  await save();
  if(saved!==snapshot()){$("snapshots").textContent="Сначала сохраните проект";return;}
  try{await request("snapshot",{name:field.value.trim()});field.value="";await listVersions();}
  catch(error){$("snapshots").textContent=error.message;}
};
$("undo").onclick=()=>travel(undo,redo);$("redo").onclick=()=>travel(redo,undo);
$("projectName").onchange=e=>edit(()=>project.name=e.target.value.trim()||project.name);
window.addEventListener("beforeunload",e=>{if(project&&snapshot()!==saved){e.preventDefault();e.returnValue="";}});

// Imported projects can store sparse channels out of order or at the same time.
// Match project.py's last-value-per-field rule without rewriting a previewed clip.
function orderedKeys(c){
  const keys=c.keyframes||[];
  if(keys.every((k,i)=>!i||k.t>keys[i-1].t))return keys;
  const points=new Map();
  for(const key of keys)points.set(key.t,{...points.get(key.t),...key});
  return [...points.values()].sort((a,b)=>a.t-b.t);
}
function transform(c,t){
  const result={},keys=orderedKeys(c);
  for(const field of axes){
    let v=c[field]??base[field],last=0;
    for(const k of keys){
      if(k[field]===undefined)continue;
      if(k.t>t){v+=(k[field]-v)*clamp((t-last)/(k.t-last),0,1);break;}
      last=k.t;v=k[field];
    }
    result[field]=v;
  }
  return result;
}
const isTimed=c=>["video","audio"].includes(c.kind);
function media(c){
  if(nodes.has(c.id))return nodes.get(c.id);
  const a=asset(c);if(!a)return null;
  const n=c.kind==="image"?new Image():document.createElement(c.kind);
  if(isTimed(c)){n.preload="auto";n.playsInline=true;n.onseeked=()=>{if(!playing)paint();};n.onloadeddata=()=>paint();}
  else n.onload=()=>paint();
  n.onerror=()=>toast("Не удалось открыть «"+a.name+"» в браузере.",true);
  nodes.set(c.id,n);n.src=window.reelFullPreview&&a.original?a.original:a.src;
  return n;
}
const ctx=$("canvas").getContext("2d",{alpha:false});
function lettering(c,w){
  const size=c.fontSize||64;
  const style=c.titleStyle, family=JSON.stringify(style?.family||"Arial");
  const stroke=style?.outline??.075, shadow=(style?.shadow||0)*size;
  ctx.font=(style?.bold===false?"":"bold ")+size+"px "+family+", Arial, sans-serif";
  ctx.textAlign="center";ctx.textBaseline="middle";
  const lines=[];
  for(const para of c.text.split("\n")){
    let line="";
    for(const word of para.split(/\s+/)){
      if(line&&ctx.measureText(line+" "+word).width>w*.86){lines.push(line);line="";}
      line+=(line?" ":"")+word;
    }
    lines.push(line);
  }
  ctx.lineWidth=size*stroke*2;ctx.lineJoin="round";
  lines.forEach((s,i)=>{
    const y=(i-(lines.length-1)/2)*size*1.12;
    if(shadow){
      ctx.fillStyle=ctx.strokeStyle="#000000ac";
      if(stroke)ctx.strokeText(s,shadow*.5,y+shadow);
      ctx.fillText(s,shadow*.5,y+shadow);
    }
    ctx.fillStyle=c.color||"#fff";ctx.strokeStyle="#101118";
    if(stroke)ctx.strokeText(s,0,y);
    ctx.fillText(s,0,y);
  });
}
function layer(c,n,t,gain){
  const {width:w,height:h}=project,tf=transform(c,t);
  ctx.save();
  ctx.translate(tf.x*w,tf.y*h);ctx.rotate(tf.rotation*Math.PI/180);ctx.scale(tf.scale,tf.scale);
  ctx.globalAlpha=clamp(tf.opacity*gain,0,1);
  if(c.kind==="text")lettering(c,w);
  else{
    const nw=n.videoWidth||n.naturalWidth,nh=n.videoHeight||n.naturalHeight;
    if(!nw||!nh){ctx.restore();return;}
    const contained=c.fit==="contain";
    const scale=(contained?Math.min:Math.max)(w/nw,h/nh),dw=nw*scale,dh=nh*scale;
    const bw=contained?dw:w,bh=contained?dh:h,r=Math.min(bw,bh);
    ctx.beginPath();
    if(c.maskPath?.length>=3){
      for(const [x,y] of c.maskPath)ctx.lineTo((x-.5)*bw,(y-.5)*bh);ctx.closePath();
    }else if(c.mask==="circle")ctx.arc(0,0,r/2,0,2*Math.PI);
    else if(c.mask==="ellipse")ctx.ellipse(0,0,bw/2,bh/2,0,0,2*Math.PI);
    else if(c.mask==="rounded"&&ctx.roundRect)ctx.roundRect(-bw/2,-bh/2,bw,bh,r*.12);
    else ctx.rect(-bw/2,-bh/2,bw,bh);
    ctx.clip();
    ctx.filter=window.automationFilter?.(c.effect,tf,Math.min($("canvas").width,$("canvas").height)*tf.scale)||({mono:"grayscale(1)",warm:"sepia(.25) saturate(1.2)",cool:"hue-rotate(15deg) saturate(1.1)",vivid:"saturate(1.45) contrast(1.10)",blur:"blur("+(.012*Math.min($("canvas").width,$("canvas").height))+"px)"})[c.effect]||"none";
    ctx.drawImage(n,-dw/2,-dh/2,dw,dh);
  }
  ctx.restore();
}
function paint(){
  if(!project)return;
  const {width:w,height:h}=project;
  ctx.setTransform($("canvas").width/w,0,0,$("canvas").height/h,0,0);
  ctx.fillStyle=project.background||"#10141c";ctx.fillRect(0,0,w,h);
  const now=Math.min(position,Math.max(0,length()-.5/project.fps));
  const live=new Set(), states=project.trackSettings||{};
  const solo=project.clips.some(c=>states[c.track]?.solo);
  for(const c of [...project.clips].sort((a,b)=>a.track-b.track)){
    const t=now-c.at;
    if(t<-.00001||t>=c.duration-.00001)continue;
    const row=states[c.track]||{};
    const fade=Math.min(1,c.fadeIn?t/c.fadeIn:1,c.fadeOut?(c.duration-t)/c.fadeOut:1);
    if(c.kind==="text"){if(!row.hidden)layer(c,null,t,fade);continue;}
    const n=media(c);if(!n)continue;live.add(c.id);
    if(isTimed(c)){
      const speed=c.speed??1, target=Math.max(0,(c.offset||0)+t*speed);
      n.volume=clamp(transform(c,t).volume*(row.gain??1)*fade,0,1);
      n.muted=muted||n.volume===0||row.mute||(solo&&!row.solo);
      n.playbackRate=speed;
      if(n.readyState>=1&&Math.abs(n.currentTime-target)>(playing?.115:.45/project.fps)&&(!playing||!n.seeking))n.currentTime=target;
      if(playing&&n.paused&&!n.ended)n.play().catch(()=>{});
      if(!playing&&!n.paused)n.pause();
    }
    if(c.kind!=="audio"&&!row.hidden)layer(c,n,t,fade);
  }
  for(const [id,n] of nodes)if(!live.has(id)&&n.pause&&!n.paused)n.pause();
}
function frameSize(){
  if(!project)return;
  const {width:w,height:h}=project;
  const s=Math.min(($("stage").clientWidth-28)/w,$("stage").clientHeight/h);
  $("frame").style.cssText="width:"+w*s+"px;height:"+h*s+"px";
  const quality=Math.min(1,1080/Math.max(w,h));
  $("canvas").width=Math.round(w*quality);$("canvas").height=Math.round(h*quality);
  paint();
}
function cursor(){
  $("cursor").style.left=(rail+position*pps)+"px";
  $("time").textContent=clock(position);$("total").textContent="/ "+clock(length());
  if(playing){
    const view=$("tracks");
    if(position*pps>view.scrollLeft+view.clientWidth-rail-12||position*pps<view.scrollLeft)
      view.scrollLeft=Math.max(0,position*pps-view.clientWidth*.3);
  }
}
function pause(){
  playing=false;$("play").innerHTML=icon("play");
  for(const n of nodes.values())if(n.pause)n.pause();
}
function seek(t,update=true){
  pause();position=clamp(snapTime(t),0,length());paint();cursor();buttons();
  if(update)inspector();
}
function tick(time){
  if(!playing)return;
  if(time-lastDraw>15){
    lastDraw=time;position=Math.max(0,(time-anchor)/1000);
    if(position>=length()){seek(length());return;}
    cursor();paint();
  }
  requestAnimationFrame(tick);
}
$("play").onclick=()=>{
  if(playing){seek(position);return;}
  if(!length())return;
  if(position>=length()-.001)position=0;
  playing=true;anchor=performance.now()-position*1000;$("play").innerHTML=icon("pause");paint();requestAnimationFrame(tick);
};
$("prev").onclick=()=>seek(position-1/project.fps);$("next").onclick=()=>seek(position+1/project.fps);
$("mute").onclick=()=>{muted=!muted;$("mute").innerHTML=icon(muted?"muted":"volume");paint();};
$("safe").onclick=()=>{$("guides").hidden=!$("guides").hidden;$("safe").classList.toggle("active",!$("guides").hidden);};
$("full").onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await $("viewer").requestFullscreen();}catch(e){toast("Полноэкранный режим недоступен");}};

function nextLayer(){
  for(let n=project.clips.length?topTrack()+1:0;n<=31;n++)if(!locked.has(n))return n;
  return project.clips.find(c=>!locked.has(c.track))?.track??0;
}
function add(c,duplicate=false){
  if(locked.has(c.track))return toast("Дорожка заблокирована");
  if(!duplicate)window.dispatchEvent(new CustomEvent("reel:new-clip",{detail:c}));
  edit(()=>{selected=c.id;project.clips.push(c);position=c.at;});
  $("tracks").scrollTop=0;
}
function place(a,scene,at=position,track=nextLayer()){
  const offset=scene?.start||0;
  let duration=scene?scene.end-offset:a.duration||3;
  if(a.kind==="image")duration=Math.min(3,length()-at)||3;
  const clip={id:uid(),path:a.path,kind:a.kind,at:Math.max(0,snapTime(at)),track,duration:Math.max(1/project.fps,snapTime(duration))};
  if(isTimed(a))clip.offset=offset;
  add(clip);
}
let dragAsset,semanticEnabled=false,ranked=null;
let indexing=0,sceneTimer,scenePoll=0,sceneFailures=0;
function watchScenes(delay=0){
  clearTimeout(sceneTimer);
  const ticket=++scenePoll;
  sceneTimer=setTimeout(async()=>{
    try{
      const state=await request("scenes?after="+scenes.length);
      if(ticket!==scenePoll)return;
      scenes=scenes.concat(state.scenes);
      semanticEnabled=state.semantic;
      indexing=state.indexing;
      if(state.indexErrors.length>sceneFailures){
        sceneFailures=state.indexErrors.length;
        toast("Нет описания для «"+state.indexErrors[sceneFailures-1]+"». Видео доступно в файлах.",true);
      }
      if(state.scenes.length||!indexing)library();
      if(indexing)watchScenes(1200);
    }catch(error){
      if(ticket===scenePoll){toast(error.message,true);watchScenes(4000);}
    }
  },delay);
}
$("meaning").onclick=async()=>{
  const text=$("search").value.trim();
  if(!text)return toast("Опишите сцену, например: a boat on the lake");
  const button=$("meaning");
  button.disabled=true;button.textContent="Ищем в кадрах…";
  try{
    const ids=await request("rank",{query:text});
    if(showScenes&&text===$("search").value.trim()){
      const lookup=new Map(scenes.map(item=>[item.id,item]));
      ranked=ids.map(id=>lookup.get(id)).filter(Boolean);library();
    }
  }catch(e){toast(e.message,true);}
  finally{button.disabled=false;button.textContent="Найти по смыслу";}
};
$("phrase").onclick=async()=>{
  const text=$("search").value.trim();
  if(!text)return toast("Введи фразу из записи");
  try{
    const found=await request("quotes",{phrase:text});
    if(showScenes&&$("search").value.trim()===text){
      ranked=found;library();
      if(!found.length)toast("Точная фраза не найдена в расшифровках");
    }
  }catch(err){toast(err.message,true);}
};
$("search").onkeydown=e=>{
  if(e.key==="Enter"&&showScenes){
    if(e.shiftKey&&!$("phrase").hidden)$("phrase").click();
    else if(semanticEnabled)$("meaning").click();
  }
};
function library(){
  $("scenesTab").textContent=indexing?"Сцены · анализ…":"Сцены";
  $("filesTab").classList.toggle("active",!showScenes);$("scenesTab").classList.toggle("active",showScenes);
  $("search").placeholder=showScenes?"Слова, сцены, текст":"Поиск по файлам";
  $("phrase").hidden=!(showScenes&&scenes.some(s=>s.words?.length));
  $("meaning").hidden=!(showScenes&&semanticEnabled);
  const q=showScenes&&ranked?"":$("search").value.trim().toLowerCase();
  const root=$("media");root.replaceChildren();
  for(const item of showScenes?(ranked||scenes):assets){
    const scene=showScenes?item:null,a=scene?asset(scene):item;
    if(!a)continue;
    const desc=[a.name,item.description,item.ocr,item.speech,item.searchTerms,...(item.labels||[])].join(" ").toLowerCase();
    if(!q.split(/\s+/).every(word=>desc.includes(word)))continue;
    const el=document.createElement("div"),thumb=item.thumbnail||a.thumb;
    el.className="asset";el.draggable=true;
    el.title=scene?[a.name,item.description,item.ocr,item.speech,...(item.labels||[]).filter(label=>label!==item.description)].filter(Boolean).join("\n"):a.name;
    const duration=scene?item.end-item.start:a.duration;
    el.innerHTML=`<div class="thumb">${thumb?`<img draggable="false" alt="" src="${esc(thumb)}">`:icon(a.kind)}
      ${duration&&a.kind!=="image"?`<small>${clock(duration)}</small>`:""}<button title="Добавить на таймлайн">${icon("plus")}</button></div>
      <div>${scene?short(scene.start)+" · ":""}${esc(a.name)}
      ${scene?.description?`<span style="display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;white-space:normal;overflow:hidden;color:var(--muted);margin-top:4px">${esc(scene.description)}</span>`:""}</div>`;
    if(scene?.scene_ids){
      const speech=document.createElement("span");
      speech.style.cssText="display:block;white-space:normal";speech.textContent=scene.speech;
      el.lastElementChild.append(speech);
    }
    el.querySelector("button").onclick=()=>place(a,scene);
    el.ondblclick=e=>{if(!e.target.closest("button"))place(a,scene);};
    el.ondragstart=e=>{dragAsset={a,scene};e.dataTransfer.effectAllowed="copy";e.dataTransfer.setData("text/plain",a.name);};
    el.ondragend=()=>{dragAsset=null;};
    el.onclick=()=>{document.querySelectorAll(".asset").forEach(i=>i.classList.toggle("focused",i===el));};
    root.append(el);
  }
  if(!root.childElementCount)root.innerHTML=`<div class="empty">${showScenes&&indexing?"Описываем сцены на этом устройстве…":q?"Ничего не найдено":showScenes?"Импортируйте видео, чтобы увидеть сцены.":"Импортируйте файлы для монтажа."}</div>`;
}
$("filesTab").onclick=()=>{ranked=null;showScenes=false;$("search").value="";library();};
$("scenesTab").onclick=()=>{ranked=null;showScenes=true;$("search").value="";library();};
$("search").oninput=()=>{ranked=null;library();};
$("import").onclick=$("dropPrompt").onclick=()=>$("picker").click();
async function importFiles(files){
  for(const file of [...files]){
    try{
      $("import").disabled=true;toast("Импортируем "+file.name);
      const {asset:a}=await request("import?name="+encodeURIComponent(file.name),file,true);
      if(!assets.some(old=>old.path===a.path))assets.push(a);
      if(a.kind==="video"){indexing++;watchScenes();}
      $("filesTab").click();toast("Добавлено в медиа · "+a.name);
    }catch(e){toast(e.message,true);}
    finally{$("import").disabled=false;}
  }
  $("picker").value="";
}
$("picker").onchange=e=>importFiles(e.target.files);
document.ondragover=e=>{e.preventDefault();if(!dragAsset)$("library").classList.add("over");};
document.ondragleave=e=>{if(!e.relatedTarget)$("library").classList.remove("over");};
document.ondrop=e=>{e.preventDefault();$("library").classList.remove("over");if(e.dataTransfer.files.length)importFiles(e.dataTransfer.files);};

function clipTime(c){return clamp(snapTime(position-c.at),0,c.duration);}
function maximum(c){
  const mediaLength=asset(c)?.duration;
  return isTimed(c)&&mediaLength?Math.max(1/project.fps,snapTime((mediaLength-(c.offset||0))/(c.speed||1))):3600;
}
function trim(c,from,to){
  const duration=to-from;
  const result={...c,at:c.at+from,duration};
  if(isTimed(c))result.offset=Math.max(0,(c.offset||0)+from*(c.speed||1));
  if(c.keyframes?.length){
    const keys=orderedKeys(c).filter(k=>k.t>=from&&k.t<=to).map(k=>({...k,t:k.t-from}));
    if(from>0)Object.assign(result,transform(c,from));
    if(to<c.duration&&c.keyframes.some(k=>k.t>to)){
      // Only curves that extend past the cut need a new endpoint.
      const end=keys.find(k=>Math.abs(k.t-duration)<.00001)||{t:duration};
      const values=transform(c,to);
      for(const field of axes){
        if(c.keyframes.some(k=>k.t>to&&k[field]!==undefined))end[field]=values[field];
      }
      if(!keys.includes(end))keys.push(end);
    }
    result.keyframes=keys;
  }
  for(const f of ["fadeIn","fadeOut"])if(result[f])result[f]=Math.min(result[f],duration);
  return result;
}
$("split").onclick=()=>edit(()=>{
  const c=current(),t=clipTime(c);
  if(!movable()||t<=0||t>=c.duration)return;
  const left=trim(c,0,t),right=trim(c,t,c.duration);
  left.fadeOut=0;right.fadeIn=0;
  right.id=uid();selected=right.id;project.clips.splice(project.clips.indexOf(c),1,left,right);
});
$("duplicate").onclick=()=>{const c=current();if(c)add({...structuredClone(c),id:uid(),at:c.at+c.duration},true);};
$("delete").onclick=()=>{if(movable())edit(()=>{project.clips=project.clips.filter(c=>c.id!==selected);selected=null;});};
$("addText").onclick=()=>{
  const at=snapTime(position);
  add({id:uid(),kind:"text",track:nextLayer(),text:"Новый текст",at,duration:Math.min(3,Math.max(0,length()-at))||3,y:.28,fontSize:Math.max(16,Math.round(project.width*.065))});
  $("properties").querySelector("textarea")?.select();
};
$("addLayer").onclick=()=>{extraTrack=Math.min(31,Math.max(topTrack(),extraTrack)+1);timeline();buttons();$("tracks").scrollTop=0;};
const timelineTime=e=>(e.clientX-$("strip").getBoundingClientRect().left-rail)/pps;
const laneAt=e=>document.elementFromPoint(e.clientX,e.clientY)?.closest(".lane");
function drag(e,move,finish){
  e.preventDefault();
  const release=ev=>{window.removeEventListener("pointermove",move);window.removeEventListener("pointerup",release);window.removeEventListener("pointercancel",release);finish(ev);};
  window.addEventListener("pointermove",move);window.addEventListener("pointerup",release);window.addEventListener("pointercancel",release);
}
function scrub(e){
  if(e.target.closest(".rail"))return;
  if(e.shiftKey && length()){
    const origin=timelineTime(e);
    drag(e,ev=>setRange(origin,timelineTime(ev)),()=>drawRange());
    return;
  }
  const update=ev=>seek(timelineTime(ev),false);
  update(e);drag(e,update,()=>inspector());
}
$("ruler").onpointerdown=$("cursor").onpointerdown=scrub;
function grab(e,c,el){
  if(e.button!==0)return;
  e.stopPropagation();pause();choose(c.id);
  if(!movable())return;
  const before=historyEntry(),orig=structuredClone(c),edge=e.target.dataset.edge;
  let moved=false;
  const points=[0,position,...project.clips.filter(k=>k.id!==c.id).flatMap(k=>[k.at,k.at+k.duration])];
  const align=(v,width=0)=>{
    let best=8/pps,delta=0;
    if(snap)for(const p of points)for(const d of [p-v,p-v-width])if(Math.abs(d)<best){delta=d;best=Math.abs(d);}
    return snapTime(v+delta);
  };
  drag(e,ev=>{
    const dx=ev.clientX-e.clientX,dy=ev.clientY-e.clientY;
    if(!moved&&Math.hypot(dx,dy)<3)return;
    moved=true;
    const min=1/project.fps;
    if(edge==="left"){
      const earliest=isTimed(orig)?Math.max(-orig.at,-(orig.offset||0)/(orig.speed||1)):-orig.at;
      const start=clamp(align(orig.at+dx/pps)-orig.at,earliest,orig.duration-min);
      Object.assign(c,trim(orig,start,orig.duration));
    }else if(edge==="right"){
      const end=clamp(align(orig.at+orig.duration+dx/pps)-orig.at,min,maximum(orig));
      Object.assign(c,trim(orig,0,end));
    }else{
      c.at=Math.max(0,align(orig.at+dx/pps,orig.duration));
      const lane=laneAt(ev);
      if(lane&&!locked.has(+lane.dataset.track)){c.track=+lane.dataset.track;if(lane!==el.parentElement)lane.append(el);}
    }
    geometry(el,c);paint();
  },()=>{
    if(!moved){seek(clamp(timelineTime(e),c.at,c.at+c.duration-1/project.fps));return;}
    commit(before);
  });
}
function geometry(el,c){
  el.style.left=(rail+c.at*pps)+"px";el.style.width=(c.duration*pps)+"px";
}
function timeline(){
  if(!project)return;
  rail=parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--rail"));
  const span=$("tracks").clientWidth-rail-22,duration=Math.max(length(),1);
  pps=Math.max(.2,span/duration)*Math.pow(2,+$("zoom").value/25);
  $("strip").style.width=Math.max(rail+duration*pps+24,$("tracks").clientWidth)+"px";
  const step=[.1,.2,.5,1,2,5,10,20,30,60,120,300,600].find(s=>s*pps>=65)||1200;
  let marks='<div class="rail">ВРЕМЯ</div>';
  for(let i=0;i*step/5<=duration;i++){
    const t=i*step/5;
    marks+=`<span class="${i%5?"minor":""}" style="left:${rail+t*pps}px">${i%5?"":step<1?clock(t):short(t)}</span>`;
  }
  $("ruler").innerHTML=marks;drawRange();
  for(const marker of project.markers||[]){
    if(marker.at>duration)continue;
    const pin=document.createElement("button");pin.className="cue";
    pin.style.left=(rail+marker.at*pps-5)+"px";pin.title=clock(marker.at)+" · "+marker.label;
    pin.onpointerdown=e=>e.stopPropagation();pin.onclick=()=>seek(marker.at);
    $("ruler").append(pin);
  }
  $("lanes").replaceChildren();
  for(let j=Math.max(extraTrack,topTrack());j>=0;j--){
    const lane=document.createElement("div"),items=project.clips.filter(c=>c.track===j);
    lane.className="lane";lane.dataset.track=j;
    lane.innerHTML=`<div class="rail">${icon(items[0]?.kind||"layers")}<span>${pad(j+1)}</span><span class="space"></span><button class="${locked.has(j)?"active":""}" title="Блокировка дорожки">${icon(locked.has(j)?"lock":"open")}</button></div>`;
    const state=project.trackSettings?.[j]||{},tag=lane.querySelector("span");
    tag.className="trackName";tag.textContent=state.name||pad(j+1);
    tag.title=(state.name||"Дорожка "+(j+1))+" · Микшер";
    tag.onclick=()=>$("mixer").click();
    lane.classList.toggle("quiet",!!(state.mute||state.hidden));
    lane.classList.toggle("solo",!!state.solo);
    lane.querySelector("button").onclick=()=>{if(locked.has(j))locked.delete(j);else locked.add(j);refresh();};
    lane.onpointerdown=e=>{if(e.target===lane){choose(null);scrub(e);}};
    lane.ondragover=e=>{if(dragAsset){e.preventDefault();lane.classList.add("target");}};
    lane.ondragleave=()=>lane.classList.remove("target");
    lane.ondrop=e=>{if(dragAsset){e.preventDefault();lane.classList.remove("target");place(dragAsset.a,dragAsset.scene,timelineTime(e),j);dragAsset=null;}};
    for(const c of items){
      const el=document.createElement("div");
      el.className="clip "+c.kind+(selected===c.id?" selected":"");
      el.dataset.id=c.id;el.title=title(c)+" · "+clock(c.duration);
      geometry(el,c);
      el.innerHTML=`<div class="film"></div><div class="clipTitleBar">${icon(c.kind)}<span>${esc(title(c))}</span></div>
        <div data-edge="left" class="grip"></div><div data-edge="right" class="grip end"></div>`+
        (c.keyframes||[]).map(k=>`<i class="diamond" style="left:${100*k.t/c.duration}%"></i>`).join("");
      const thumb=asset(c)?.thumb;
      if(thumb)el.querySelector(".film").style.backgroundImage="url("+JSON.stringify(thumb)+")";
      el.onpointerdown=e=>grab(e,c,el);
      lane.append(el);
    }
    $("lanes").append(lane);
  }
  cursor();
}
function zoomTo(value){
  $("zoom").value=value;timeline();$("tracks").scrollLeft=Math.max(0,position*pps-$("tracks").clientWidth*.35);
}
$("zoom").oninput=e=>zoomTo(e.target.value);
$("zoomOut").onclick=()=>zoomTo(+$("zoom").value-10);
$("zoomIn").onclick=()=>zoomTo(+$("zoom").value+10);
$("fit").onclick=()=>zoomTo(0);
$("snap").onclick=()=>{snap=!snap;$("snap").classList.toggle("active",snap);};

function inspectChange(c,key,value,t){
  if(!c){
    if(key==="fps"){
      const fps=Number(value);
      const frame=t=>Math.floor(t*fps+.500000001);
      const spans=project.clips.map(c=>[frame(c.at),frame(c.at+c.duration)]);
      if(spans.some(([a,b])=>b<=a))return toast("Короткий клип исчезнет. Увеличьте длительность.",true);
      project.fps=fps;
      project.clips.forEach((clip,i)=>{
        const [start,end]=spans[i];
        clip.at=start/fps;clip.duration=(end-start)/fps;
        for(const k of clip.keyframes||[])k.t=Math.min(k.t,clip.duration);
      });
      position=snapTime(position);return;
    }
    project[key]=key==="background"?value:Math.round(value/2)*2;return;
  }
  if(key==="track"&&locked.has(value))return toast("Дорожка заблокирована");
  if(key==="at"){c.at=snapTime(value);position=c.at;return;}
  if(key==="duration"){Object.assign(c,trim(c,0,clamp(snapTime(value),1/project.fps,maximum(c))));return;}
  if(key==="speed"){
    const prev=c.duration;
    c.duration=Math.max(1/project.fps,snapTime(prev*(c.speed||1)/value));c.speed=value;
    for(const k of c.keyframes||[])k.t=k.t*c.duration/prev;
    return;
  }
  if(key==="offset"){
    c.offset=value;c.duration=Math.min(c.duration,maximum(c));
    c.keyframes=(c.keyframes||[]).filter(k=>k.t<=c.duration);return;
  }
  if(key==="mask")delete c.maskPath;
  // Position uses a shared key button. Volume and each visual effect opt in separately.
  const animated=positionAxes.includes(key)?isPositionKey:k=>k[key]!==undefined;
  if(axes.includes(key)&&c.keyframes?.some(animated)){
    c.keyframes=orderedKeys(c);
    let frame=c.keyframes.find(k=>Math.abs(k.t-t)<.0001);
    if(!frame){frame={t};c.keyframes.push(frame);c.keyframes.sort((a,b)=>a.t-b.t);}
    frame[key]=value;
  }else c[key]=value;
}
function inspector(){
  const root=$("properties"),c=current(),t=c?clipTime(c):0;
  const scroll=root.dataset.last===String(selected)?root.scrollTop:0;
  root.dataset.last=String(selected);
  const props=c?{...base,...c,...transform(c,t),track:c.track+1}:project;
  const group=(name,body,more="")=>`<div class="group"><div class="propHeader">${name}${more}</div>${body}</div>`;
  const pair=(a,b)=>`<div class="pair">${a}${b}</div>`;
  const num=(key,min,max,unit="с",step=.01,multi=1)=>`<div class="float"><input type="number" data-prop="${key}" data-multi="${multi}" min="${min}" max="${max}" step="${step}" value="${pretty(props[key]*multi)}"><small>${unit}</small></div>`;
  const field=(label,...args)=>`<label>${label}${num(...args)}</label>`;
  const slider=(label,key,min,max)=>`<div class="line"><span>${label}</span><input aria-label="${label}" type="range" min="${min}" max="${max}" value="${pretty(props[key]*100)}" data-slider="${key}">${num(key,min,max,"%",1,100)}</div>`;
  const options=(label,key,opts)=>`<label>${label}<select data-prop="${key}">${Object.entries(opts).map(([v,n])=>`<option value="${v}" ${props[key]===v?"selected":""}>${n}</option>`).join("")}</select></label>`;
  const color=(key,label)=>`<label>${label}<input type="color" data-prop="${key}" value="${esc(props[key])}"></label>`;
  let html="";
  if(!c){
    html=group("Холст",pair(field("Ширина","width",64,4096,"px",2),field("Высота","height",64,4096,"px",2))+
      pair(color("background","Фон"),`<label>Частота<select data-prop="fps">${[24,25,30,50,60].map(f=>"<option value="+f+(project.fps===f?" selected":"")+">"+f+" кадр/с</option>").join("")}</select></label>`))+
      group("Проект",`<div class="hint">${project.clips.length} клипов · ${clock(length())}</div><div class="hint">Выберите клип на таймлайне, чтобы настроить его. Перетащите файл из медиа на нужную дорожку.</div>`);
  }else{
    const lockedHere=locked.has(c.track);
    html=group(`<div class="clipTitle">${icon(c.kind)}<span>${esc(title(c))}</span></div>`,
      pair(field("Начало","at",0,86400),field("Длительность","duration",1/project.fps,maximum(c)))+
      pair(field("Дорожка","track",1,32,"",1),isTimed(c)?field("Сдвиг в файле","offset",0,Math.max(0,(asset(c)?.duration||0)-(c.speed||1)/project.fps)):"")+
      (lockedHere?'<div class="hint">Дорожка заблокирована</div>':"")+
      (asset(c)?.alpha&&c.kind==="video"?'<div class="hint">Прозрачные области видео в предпросмотре могут выглядеть чёрными.</div>':""));
    if(c.kind==="text")html+=group(c.caption?"Субтитры":"Текст",`<textarea maxlength="2000" data-prop="text">${esc(c.text)}</textarea>`+
      pair(field("Размер","fontSize",1,1200,"px",1),color("color","Цвет")));
    if(c.kind!=="audio"){
      const keys=orderedKeys(c).filter(isPositionKey),active=keys.find(k=>Math.abs(k.t-t)<.0001);
      const addKey=`<button id="key" class="${active?"active":"subtle"}">${icon("key")}${active?"Удалить":"Ключ"}</button>`;
      html+=group("Положение",pair(field("Центр X","x",-400,500,"%",1,100),field("Центр Y","y",-400,500,"%",1,100))+
        slider("Масштаб","scale",5,500)+slider("Видимость","opacity",0,100)+
        pair(field("Поворот","rotation",-3600,3600,"°",1),c.kind==="text"?"":options("Заполнение","fit",{cover:"Заполнить",contain:"Вписать"}))+
        (keys.length?`<div class="keyList">${keys.map(k=>`<button data-k="${k.t}" class="${k===active?"active":""}">${icon("key")}${clock(k.t)}</button>`).join("")}</div><div class="hint">Изменения положения запишутся в ключ на ${clock(t)} от начала клипа.</div>`:""),addKey);
      if(c.kind!=="text")html+=group("Оформление",pair(options("Маска","mask",{none:"Нет",circle:"Круг",ellipse:"Эллипс",rounded:"Скруглить"}),
        options("Эффект","effect",{none:"Нет",mono:"Ч/б",warm:"Тёплый",cool:"Холодный",vivid:"Сочный",blur:"Размытие"}))+
        (c.maskPath?'<div class="hint">Активна маска по контуру. Выбор новой заменит её.</div>':""));
    }
    html+=group("Переходы",pair(field("Появление","fadeIn",0,c.duration),field("Затухание","fadeOut",0,c.duration)));
    if(c.kind==="audio")html+=group("Сведение",options("Роль","role",{bed:"Фон или эффект",voice:"Диктор"}));
    if(isTimed(c))html+=group("Воспроизведение",slider("Скорость","speed",25,400)+(asset(c)?.audio===false?"":slider("Громкость","volume",0,200)));
  }
  root.innerHTML=html;root.scrollTop=scroll;
  if(c&&locked.has(c.track)){root.querySelectorAll("button,input,textarea,select").forEach(n=>n.disabled=true);return;}
  root.querySelectorAll("[data-k]").forEach(b=>b.onclick=()=>seek(c.at+Number(b.dataset.k)));
  if($("key"))$("key").onclick=()=>edit(()=>{
    const keys=orderedKeys(c),active=keys.find(k=>Math.abs(k.t-t)<.0001);
    if(active&&isPositionKey(active)){
      for(const field of positionAxes)delete active[field];
      c.keyframes=Object.keys(active).length===1?keys.filter(k=>k!==active):keys;
    }else{
      const point=active||{t},values=transform(c,t);
      for(const field of positionAxes)point[field]=values[field];
      c.keyframes=active?keys:[...keys,point].sort((a,b)=>a.t-b.t);
    }
  });
  root.querySelectorAll("[data-prop]").forEach(input=>{
    const key=input.dataset.prop;
    input.onchange=()=>{
      let v=input.value;
      if(input.type==="number"){
        if(!v||!Number.isFinite(+v))return inspector();
        v=clamp(+v,+input.min,+input.max)/+input.dataset.multi;
        if(key==="track")v=Math.round(v)-1;
      }
      if(!String(v).trim())return inspector();
      edit(()=>inspectChange(c,key,v,t));
    };
  });
  root.querySelectorAll("[data-slider]").forEach(s=>{
    const input=root.querySelector('[data-prop="'+s.dataset.slider+'"]');
    s.oninput=()=>{input.value=s.value;};
    s.onchange=()=>input.onchange();
  });
}
$("projectSettings").onclick=()=>choose(null);
$("help").onclick=()=>$("shortcuts").showModal();
$("closeHelp").onclick=()=>$("shortcuts").close();
$("divider").onpointerdown=e=>{
  const h=$("timeline").clientHeight;
  drag(e,ev=>document.documentElement.style.setProperty("--tracks",clamp(h+e.clientY-ev.clientY,134,window.innerHeight-275)+"px"),timeline);
};
document.onkeydown=e=>{
  if(!project||document.querySelector("dialog[open]")||e.target.matches("input:not([type=range]),select,textarea"))return;
  if(e.altKey&&e.code==="KeyT"){e.preventDefault();$("allTools").click();return;}
  if(!e.altKey&&!e.metaKey&&!e.ctrlKey&&["KeyI","KeyO","Escape"].includes(e.code)){
    e.preventDefault();
    if(e.code==="Escape")clearRange();
    else if(e.code==="KeyI")setRange(position,getRange()?.end>position?getRange().end:length());
    else setRange(getRange()?.start<position?getRange().start:0,position);
    return;
  }
  const cmd=e.metaKey||e.ctrlKey;
  const action=cmd?{KeyZ:e.shiftKey?"redo":"undo",KeyY:"redo",KeyD:"duplicate",KeyS:"save"}[e.code]:
    {Space:"play",KeyM:"markers",KeyS:"split",KeyT:"addText",Backspace:"delete",Delete:"delete"}[e.code];
  if(action){e.preventDefault();$(action).click();}
  if(!cmd&&["ArrowRight","ArrowLeft"].includes(e.code)){
    e.preventDefault();seek(position+(e.code==="ArrowRight"?1:-1)*(e.shiftKey?1:1/project.fps));
  }
};
function refresh(){
  position=Math.min(position,length());
  for(const [id,n] of nodes)if(!project.clips.some(c=>c.id===id)){n.pause?.();n.removeAttribute("src");nodes.delete(id);}
  $("projectName").value=project.name;
  $("format").textContent=project.width+" × "+project.height+"   ·   "+project.fps+" кадр/с";
  $("play").disabled=!length();
  timeline();inspector();buttons();frameSize();
}
async function start(){
  const response=await request("project");
  project={fps:30,width:1080,height:1920,background:"#10141C",name:"Reel Studio",...response.project};
  semanticEnabled=!!response.semantic;
  indexing=response.indexing||0;
  if(indexing||response.indexErrors?.length)watchScenes(600);
  assets=response.assets||[];scenes=response.scenes||[];saved=snapshot();
  $("projectName").disabled=false;
  selected=project.clips.find(c=>c.kind==="video")?.id||project.clips[0]?.id||null;
  document.title=project.name+" · Reel Studio";
  library();refresh();
  loadWorkbench().catch(error=>toast(error.message,true));
  new ResizeObserver(frameSize).observe($("stage"));
  new ResizeObserver(timeline).observe($("tracks"));
  poll();
}
start().catch(e=>{toast(e.message,true);$("saved").textContent="Ошибка проекта";console.error(e);});

$("canvas").onpointerdown=e=>{
  const c=current();
  if(!movable()||c.kind==="audio"||e.button!==0)return;
  if(position<c.at||position>=c.at+c.duration)seek(c.at);
  pause();
  const t=clipTime(c),origin=transform(c,t),before=historyEntry(),area=$("canvas").getBoundingClientRect();
  drag(e,ev=>{
    for(const [field,delta] of [["x",(ev.clientX-e.clientX)/area.width],["y",(ev.clientY-e.clientY)/area.height]]){
      const target=clamp(origin[field]+delta,-4,5);
      inspectChange(c,field,snap&&Math.abs(.5-target)<.012?.5:pretty(target,4),t);
    }
    paint();inspector();
  },()=>commit(before));
};
$("sounds").querySelector("button").onclick=()=>$("sounds").close();
$("sound").onclick=async()=>{
  pause();
  const list=$("effectsList");
  list.textContent="Загружаем…";$("sounds").showModal();
  try{
    const options=await request("sfx");list.replaceChildren();
    for(const option of options){
      const btn=document.createElement("button");
      btn.innerHTML=icon("plus")+esc(option.name)+"<small>"+esc(option.duration)+" с</small>";
      btn.onclick=async()=>{
        for(const el of list.children)el.disabled=true;
        try{
          const {asset}=await request("sfx",{id:option.id});
          assets.push(asset);library();place(asset);$("sounds").close();
        }catch(e){list.textContent=e.message;}
      };
      list.append(btn);
    }
  }catch(e){list.textContent=e.message;}
};
const markPanel=$("markPanel");
markPanel.querySelector("button").onclick=()=>markPanel.close();
function showMarkers(){
  const list=$("markList"),rows=project.markers||[];
  list.textContent=rows.length?"":"Поставьте курсор на нужный кадр и нажмите M";
  for(const marker of [...rows].sort((a,b)=>a.at-b.at)){
    const row=document.createElement("div");
    const jump=document.createElement("button"),remove=document.createElement("button");
    jump.textContent=clock(marker.at)+" · "+marker.label;
    jump.onclick=()=>{markPanel.close();seek(marker.at);};
    remove.innerHTML=icon("delete");remove.title="Удалить маркер";
    remove.onclick=()=>{edit(()=>rows.splice(rows.indexOf(marker),1));showMarkers();};
    row.append(jump,remove);list.append(row);
  }
}
$("markers").onclick=()=>{
  pause();markPanel.showModal();showMarkers();
  $("markForm").querySelector("button").textContent="Добавить · "+clock(position);
};
$("markForm").onsubmit=e=>{
  e.preventDefault();
  const field=e.target.querySelector("input");
  if(!field.value.trim())return;
  edit(()=>{(project.markers??=[]).push({at:snapTime(position),label:field.value.trim()});});
  field.value="";markPanel.close();
};
const mixPanel=$("mixPanel");
mixPanel.querySelector("button").onclick=()=>mixPanel.close();
$("mixer").onclick=()=>{showMixer();mixPanel.showModal();};
function showMixer(){
  const target=$("mixList"),states=project.trackSettings||{},groups=new Map();
  const top=Math.max(extraTrack,topTrack()),scroll=target.scrollTop;
  target.replaceChildren();
  function controls(indices,name){
    const row=document.createElement("div"),first=states[indices[0]]||{};
    row.className="mixRow";
    const change=(prop,value)=>edit(()=>{
      project.trackSettings??={};
      for(const i of indices)(project.trackSettings[i]??={})[prop]=value;
      showMixer();
    });
    if(name){
      const label=document.createElement("strong");
      label.textContent=name;row.append(label);row.classList.add("groupBus");
    }else{
      const no=indices[0]+1;
      for(const [prop,placeholder] of [["name","Дорожка "+no],["group","Группа"]]){
        const field=document.createElement("input");field.value=first[prop]||"";
        field.maxLength=64;field.placeholder=placeholder;field.setAttribute("aria-label",placeholder+" · "+no);
        field.onchange=()=>change(prop,field.value.trim());row.append(field);
      }
    }
    for(const [prop,label,title] of [["mute","M","Выключить звук"],["solo","S","Соло"],["hidden","Скрыть","Скрыть изображение"]]){
      const btn=document.createElement("button"),active=indices.every(i=>states[i]?.[prop]);
      btn.textContent=label;btn.title=title;btn.classList.toggle("active",active);
      btn.setAttribute("aria-pressed",String(active));btn.onclick=()=>change(prop,!active);row.append(btn);
    }
    const gain=document.createElement("input");gain.type="range";gain.min=0;gain.max=200;
    gain.value=Math.round((first.gain??1)*100);gain.setAttribute("aria-label","Громкость "+(name||indices[0]+1));
    const pct=document.createElement("small");
    gain.oninput=()=>pct.textContent=gain.value+"%";gain.oninput();
    if(indices.some(i=>(states[i]?.gain??1)!==(first.gain??1)))pct.textContent="Разн.";
    gain.onchange=()=>change("gain",gain.value/100);
    row.append(gain,pct);target.append(row);
  }
  for(let i=top;i>=0;i--){
    const group=states[i]?.group;
    if(group){if(!groups.has(group))groups.set(group,[]);groups.get(group).push(i);}
  }
  for(const [name,indices] of groups)controls(indices,name);
  for(let i=top;i>=0;i--)controls([i]);
  target.scrollTop=scroll;
}
