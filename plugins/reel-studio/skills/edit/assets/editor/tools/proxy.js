(() => {
  "use strict";
  registerTool({id:"view-proxy",group:"Проект",title:"Качество предпросмотра",run:()=>{
    const originals=assets.filter(a=>a.original).length;
    const d=toolDialog("Качество предпросмотра",`
      <p class="tool-note"></p>
      <label><input type="checkbox"> Показывать оригиналы в полном разрешении</label>
      <div class="tool-actions"><button class="primary">Применить</button></div>`);
    d.querySelector("p").textContent=originals
      ? "Доступно оригиналов и облегчённых копий до 720p — "+originals+". Экспорт всегда использует оригиналы."
      : "Для текущих файлов переключение не требуется. При импорте большого MP4 редактор подготовит копию до 720p.";
    const toggle=d.querySelector("input");
    toggle.checked=!!window.reelFullPreview;
    d.querySelector(".primary").onclick=()=>{
      window.reelFullPreview=toggle.checked;
      for(const node of nodes.values()){node.pause?.();node.removeAttribute("src");}
      nodes.clear();d.close();seek(position);
    };
  }});
})();
