"use strict";
(() => {
  const $=s=>document.querySelector(s);
  const sky=$("#sky"), seek=$("#seek"), toggle=$("#toggle"), lang=$("#lang");
  const modal=$("#player"), movie=modal.querySelector("video");
  const repo="https://github.com/TrafimBrokh/reel-studio-codex";
  const films={
    "review-demo":["Keep titles in frame","Исправление титров","make_review_demo"],
    north:["Wild North","Wild North","make_demo"],
    orbit:["Orbit","Orbit","make_gallery"],
    form:["Form","Form","make_gallery"]
  };
  const query=new URLSearchParams(location.search);
  let ru=query.has("lang")?query.get("lang")==="ru":navigator.language.toLowerCase().startsWith("ru");
  function labels(){
    document.documentElement.lang=ru?"ru":"en";
    document.title=ru?"Reel Studio — монтаж видео с Codex":"Reel Studio — Open-source video editing with Codex";
    lang.textContent=ru?"EN":"RU";
    lang.setAttribute("aria-label",ru?"Switch to English":"Переключить на русский");
    $("#close").setAttribute("aria-label",ru?"Закрыть":"Close");
    seek.setAttribute("aria-label",ru?"Фоновое видео":"Background video");
    document.querySelectorAll("[data-guide]").forEach(a=>a.href=repo+(ru?"/blob/main/README.ru.md":"#readme"));
    sync();
  }
  lang.onclick=()=>{
    ru=!ru;
    labels();
    query.set("lang",ru?"ru":"en");
    if(location.protocol!=="file:")history.replaceState(null,"","?"+query+location.hash);
  };
  function sync(){
    const t=sky.currentTime||0;
    seek.value=t;
    $("#time").textContent="00:"+String(Math.floor(t)).padStart(2,"0");
    $(".elapsed").style.width=(t*10)+"%";
    toggle.querySelector("use").setAttribute("href",sky.paused?"#play":"#pause");
    toggle.setAttribute("aria-label",sky.paused?(ru?"Воспроизвести панораму":"Play panorama"):(ru?"Пауза":"Pause panorama"));
  }
  labels();
  const reduce=matchMedia("(prefers-reduced-motion: reduce)");
  let play=!reduce.matches&&!navigator.connection?.saveData, visible=true;
  const playback=()=>{
    if(!play||!visible||document.hidden||modal.open)sky.pause();
    else sky.play().catch(sync);
  };
  toggle.onclick=()=>{play=sky.paused;playback();};
  seek.oninput=()=>{sky.currentTime=+seek.value;sync();};
  for(const name of ["play","pause","timeupdate","seeked"])sky.addEventListener(name,sync);
  reduce.addEventListener("change",()=>{play=!reduce.matches;playback();});
  document.addEventListener("visibilitychange",playback);
  if("IntersectionObserver" in window){
    new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;playback();}).observe(sky);
  }
  playback();
  for(const a of document.querySelectorAll("[data-film]")){
    a.addEventListener("click",event=>{
      if(event.metaKey||event.ctrlKey||event.shiftKey||!modal.showModal)return;
      event.preventDefault();
      const id=a.dataset.film, info=films[id];
      $("#film-title").textContent=info[ru?1:0];
      $("#download").href=a.href;
      $("#source").href=repo+"/blob/main/demo/"+info[2]+".py";
      modal.classList.toggle("portrait",id!=="review-demo");
      movie.poster="media/"+id+".jpg";
      movie.src=a.href;
      modal.showModal();
      sky.pause();
      movie.play().catch(()=>{});
    });
  }
  modal.addEventListener("close",()=>{movie.pause();movie.removeAttribute("src");movie.load();playback();});
  $("#close").onclick=()=>modal.close();
  modal.onclick=event=>{
    const b=modal.getBoundingClientRect();
    if(event.target===modal&&(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom))modal.close();
  };
  const copy=$(".copycode");
  const label=copy.innerHTML;
  let reset;
  copy.onclick=async()=>{
    const code=$(".terminal pre code");
    try{
      await navigator.clipboard.writeText(code.textContent);
      copy.textContent=ru?"Скопировано":"Copied";
    }catch{
      const range=document.createRange(),selection=getSelection();
      range.selectNodeContents(code);
      selection.removeAllRanges();selection.addRange(range);
      copy.textContent=ru?"Нажми ⌘C":"Press ⌘C";
    }
    clearTimeout(reset);reset=setTimeout(()=>{copy.innerHTML=label;},2200);
  };
})();
