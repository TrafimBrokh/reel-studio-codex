"use strict";
// This file loads before editor.js. Helpers read the current edit when invoked.
let rangeChoice = null;
const workbenchTools = new Map();

function getRange() {
  if (!rangeChoice || !project) return null;
  const start = snapTime(clamp(rangeChoice.start,0,length()));
  const end = snapTime(clamp(rangeChoice.end,0,length()));
  return end > start ? {start,end} : null;
}
function clearRange(){rangeChoice=null;drawRange();}
function setRange(a,b){
  if(!Number.isFinite(a)||!Number.isFinite(b))return;
  rangeChoice={start:Math.min(a,b),end:Math.max(a,b)};
  drawRange();
}
function drawRange(){
  const span=getRange(), ruler=$("ruler");
  ruler.querySelector(".scopeBar")?.remove();
  $("scope").classList.toggle("active",!!span);
  $("scope").lastChild.textContent=span?pretty(span.end-span.start,2)+" с":"Отрезок";
  if(!span)return;
  const bar=document.createElement("i");
  bar.className="scopeBar";bar.style.left=(rail+pps*span.start)+"px";
  bar.style.width=(pps*(span.end-span.start))+"px";
  ruler.append(bar);
}
function rangePicker(){
  const span=getRange()||{start:0,end:snapTime(length())};
  const d=toolDialog("Отрезок на таймлайне",`
    <div class="tool-fields">
      <label>Начало, с<input type="number" step="any" min="0" value="${pretty(span.start,5)}"></label>
      <label>Конец, с<input type="number" step="any" min="0" value="${pretty(span.end,5)}"></label>
    </div>
    <p class="tool-note">Клавиши I и O задают границы. Можно протянуть мышью по шкале времени с зажатым Shift. Esc снимает выделение.</p>
    <div class="tool-actions"><button>Сбросить</button><button class="primary">Выделить</button></div>`);
  const [reset,apply]=d.querySelectorAll(".tool-actions button");
  reset.onclick=()=>{clearRange();d.close();};
  apply.onclick=()=>{
    const [a,b]=Array.from(d.querySelectorAll("input"),i=>i.valueAsNumber);
    if(!(a>=0&&snapTime(b)>snapTime(a)&&snapTime(b)<=snapTime(length()))){
      d.querySelector("p").textContent="Укажи начало и конец в пределах таймлайна.";return;
    }
    setRange(a,b);d.close();seek(a);
  };
}
function registerTool(item){
  if(!item.id||!item.title||typeof item.run!=="function"||workbenchTools.has(item.id))
    throw Error("Ошибочное описание инструмента");
  workbenchTools.set(item.id,item);
}
function toolDialog(titleText,bodyHtml){
  pause();
  const d=document.createElement("dialog");
  d.className="workbench";d.setAttribute("aria-label",titleText);
  d.innerHTML=`<div class="panelTitle"><strong>${esc(titleText)}</strong><span class="space"></span><button aria-label="Закрыть" class="dismiss">${icon("close")}</button></div><div class="tool-body">${bodyHtml}</div>`;
  document.body.append(d);
  d.querySelector(".dismiss").onclick=()=>d.close();
  d.addEventListener("close",()=>d.remove(),{once:true});
  d.showModal();return d;
}
async function importResult(next){
  const before=snapshot();
  const data=await request("project");
  if(before!==snapshot())throw Error("Монтаж изменился, повтори операцию");
  assets=data.assets;library();
  edit(()=>{
    for(const n of nodes.values()){n.pause?.();n.removeAttribute("src");}
    nodes.clear();project=next;if(!current())selected=null;
  });
}
function openWorkbench(){
  const d=toolDialog("Инструменты",'<div class="tool-catalog"></div>');
  const host=d.querySelector(".tool-catalog");
  for(const group of new Set(["Монтаж","Графика","Звук","Проект", ...Array.from(workbenchTools.values(),x=>x.group)])){
    const list=Array.from(workbenchTools.values()).filter(x=>x.group===group);
    if(!list.length)continue;
    const block=document.createElement("section");
    block.innerHTML="<h3>"+esc(group)+"</h3>";
    for(const tool of list.sort((a,b)=>a.title.localeCompare(b.title,"ru"))){
      const b=document.createElement("button");
      b.textContent=tool.title;b.dataset.tool=tool.id;
      b.onclick=async()=>{d.close();try{await tool.run();}catch(err){toast(err.message,true);}};
      block.append(b);
    }
    host.append(block);
  }
}
async function loadWorkbench(){
  $("scope").onclick=rangePicker;
  $("allTools").onclick=openWorkbench;
  registerTool({id:"scope",group:"Монтаж",title:"Выбрать отрезок",run:rangePicker});
  const data=await request("tools");
  await Promise.all(data.scripts.map(path=>new Promise(resolve=>{
    const tag=document.createElement("script");tag.src=path;tag.onload=resolve;
    tag.onerror=()=>{toast("Не загрузился модуль "+path,true);resolve();};
    document.head.append(tag);
  })));
  $("allTools").disabled=false;
  paint();
}
