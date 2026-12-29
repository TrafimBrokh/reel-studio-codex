(() => {
  "use strict";
  const processor = "reel-voice-input";
  // This same-origin script also runs in the audio rendering thread. Its output
  // stays silent, so microphone samples never feed back through the speakers.
  if (typeof AudioWorkletProcessor !== "undefined") {
    registerProcessor(processor, class extends AudioWorkletProcessor {
      process(inputs) {
        const channel = inputs[0]?.[0];
        if (channel) this.port.postMessage(channel);
        return true;
      }
    });
    return;
  }

  const scriptURL = document.currentScript?.src;
  const rate = 48000, limit = 300;

  async function wav(samples, sourceRate) {
    // Capture at the device rate and ask Web Audio to resample when necessary.
    if (sourceRate !== rate) {
      const render = new OfflineAudioContext(1, Math.round(samples.length * rate / sourceRate), rate);
      const source = render.createBufferSource();
      source.buffer = render.createBuffer(1, samples.length, sourceRate);
      source.buffer.copyToChannel(samples, 0);
      source.connect(render.destination);
      source.start();
      samples = (await render.startRendering()).getChannelData(0);
    }
    const size = samples.length * 2;
    const data = new DataView(new ArrayBuffer(44 + size));
    function tag(at, text) {
      for (let i = 0; i < text.length; i++) data.setUint8(at + i, text.charCodeAt(i));
    }
    tag(0, "RIFF");
    data.setUint32(4, 36 + size, true);
    tag(8, "WAVEfmt ");
    data.setUint32(16, 16, true);
    data.setUint16(20, 1, true); // PCM
    data.setUint16(22, 1, true); // mono
    data.setUint32(24, rate, true);
    data.setUint32(28, rate * 2, true);
    data.setUint16(32, 2, true);
    data.setUint16(34, 16, true);
    tag(36, "data");
    data.setUint32(40, size, true);
    for (let i = 0; i < samples.length; i++) {
      const s = clamp(samples[i], -1, 1);
      data.setInt16(44 + 2 * i, Math.round(s * (s < 0 ? 32768 : 32767)), true);
    }
    return new Blob([data.buffer], {type: "audio/wav"});
  }

  async function inputNode(context, receive) {
    if (context.audioWorklet && scriptURL) {
      try {
        await context.audioWorklet.addModule(scriptURL);
        const node = new AudioWorkletNode(context, processor, {channelCount: 1, channelCountMode: "explicit"});
        node.port.onmessage = event => receive(event.data);
        return node;
      } catch (error) {
        if (!context.createScriptProcessor || context.state === "closed") throw error;
      }
    }
    // Older WebKit or a browser that cannot load the worklet module.
    const node = context.createScriptProcessor(2048, 1, 1);
    node.onaudioprocess = event => receive(event.inputBuffer.getChannelData(0));
    return node;
  }

  function run() {
    pause();
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context || !navigator.mediaDevices?.getUserMedia)
      return toast("Микрофон недоступен. Откройте локальный редактор в Safari или Chrome.", true);
    const at = snapTime(position);
    const occupied = new Set(project.clips.map(c => c.track));
    const preferred = nextLayer();
    const tracks = Array.from({length: 32}, (_, i) => (preferred + i) % 32);
    const track = tracks.find(i => !locked.has(i) && !occupied.has(i));
    if (track === undefined) return toast("Освободите или разблокируйте дорожку для записи.", true);
    if (at > 86400) return toast("Переместите курсор в первые 24 часа проекта.", true);

    const dialog = toolDialog("Запись с микрофона", `
      <p class="tool-note">Начало · ${clock(at)} · Дорожка ${track + 1} · До 5 минут</p>
      <p class="tool-note">До добавления на таймлайн запись остаётся в браузере. При закрытии окна дубль удалится.</p>
      <p role="status">Нажмите «Записать» и разрешите доступ к микрофону.</p>
      <p><meter min="0" max="1" value="0" aria-label="Уровень микрофона" hidden></meter>
        <output hidden></output></p>
      <audio controls hidden aria-label="Прослушать дубль"></audio>
      <div class="tool-actions">
        <button class="primary" data-start>Записать</button>
        <button class="primary" data-stop hidden>Остановить</button>
        <button class="primary" data-insert hidden>Добавить на таймлайн</button>
      </div>`);
    const get = selector => dialog.querySelector(selector);
    const start = get("[data-start]"), stop = get("[data-stop]"), insert = get("[data-insert]");
    const status = get("[role=status]"), meter = get("meter"), elapsed = get("output"), audio = get("audio");
    let active, take, preview;

    function clearPreview() {
      if (!preview) return;
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      audio.hidden = insert.hidden = true;
      URL.revokeObjectURL(preview);
      preview = take = null;
    }
    function release() {
      if (!active) return;
      const {context, stream, node, timer} = active;
      active.samples = null;
      active = null;
      clearTimeout(timer);
      stream?.getTracks().forEach(t => {
        t.onended = null;
        t.stop();
      });
      node?.port?.close();
      node?.disconnect();
      context.close().catch(() => {});
    }
    function onHidden(event) {
      if (event.type === "pagehide" || document.hidden) finish();
    }
    document.addEventListener("visibilitychange", onHidden);
    window.addEventListener("pagehide", onHidden);
    dialog.addEventListener("close", () => {
      release();
      clearPreview();
      document.removeEventListener("visibilitychange", onHidden);
      window.removeEventListener("pagehide", onHidden);
    });

    async function finish(message) {
      if (!active) return;
      const {samples, count, context} = active;
      release();
      meter.hidden = stop.hidden = elapsed.hidden = true;
      start.hidden = false;
      start.textContent = "Записать ещё раз";
      try {
        if (count < context.sampleRate / project.fps)
          throw Error(message || "Слишком короткий дубль. Попробуйте ещё раз.");
        status.textContent = "Подготовка WAV…";
        const blob = await wav(samples.subarray(0, count), context.sampleRate);
        if (!dialog.open) return;
        take = blob;
        audio.src = preview = URL.createObjectURL(blob);
        audio.hidden = insert.hidden = false;
        status.textContent = (message || "Прослушайте дубль") + " · " + clock(count / context.sampleRate);
      } catch (error) {
        status.textContent = error.message;
      } finally {
        start.disabled = false;
      }
    }
    stop.onclick = () => finish();
    start.onclick = async () => {
      start.disabled = true;
      clearPreview();
      status.textContent = "Подключение микрофона…";
      let session = null;
      try {
        const context = new Context();
        session = active = {context, count: 0, peak: 0};
        const receive = block => {
          if (active !== session || !session.samples) return;
          const {samples, count} = session;
          if (!count) {
            clearTimeout(session.timer);
            session.timer = setTimeout(() => finish(), limit * 1000);
          }
          const chunk = block.subarray(0, samples.length - count);
          samples.set(chunk, count);
          session.count += chunk.length;
          for (const value of chunk) session.peak = Math.max(session.peak, Math.abs(value));
          if (!count || session.count / context.sampleRate - session.shown >= .05) {
            session.shown = session.count / context.sampleRate;
            elapsed.textContent = clock(session.shown);
            meter.value = session.peak;
            session.peak = 0;
          }
          if (session.count >= samples.length) finish();
        };
        const mic = Promise.resolve().then(() =>
          navigator.mediaDevices.getUserMedia({audio: true, video: false})
        ).then(stream => {
          if (active !== session || !dialog.open) {
            stream.getTracks().forEach(t => t.stop());
            return;
          }
          session.stream = stream;
          session.timer = setTimeout(() => finish("Нет сигнала с микрофона"), 10000);
        });
        const [, node] = await Promise.all([context.resume(), inputNode(context, receive), mic]);
        if (active !== session || !dialog.open) return;
        session.node = node;
        session.samples = new Float32Array(limit * context.sampleRate);
        const ended = () => { if (active === session) finish("Запись прервана"); };
        session.stream.getAudioTracks().forEach(t => { t.onended = ended; });
        node.onprocessorerror = ended;
        context.createMediaStreamSource(session.stream).connect(node);
        node.connect(context.destination);
        start.hidden = true;
        elapsed.textContent = clock(0);
        meter.value = 0;
        stop.hidden = meter.hidden = elapsed.hidden = false;
        status.textContent = "Идёт запись";
        stop.focus();
      } catch (error) {
        if (session && active !== session) return;
        release();
        status.textContent = error.name === "NotAllowedError"
          ? "Разрешите доступ к микрофону в браузере и настройках системы."
          : "Не удалось подключить микрофон. Проверьте устройство и повторите попытку.";
        start.disabled = false;
      }
    };
    insert.onclick = async () => {
      if (!take || insert.disabled) return;
      audio.pause();
      status.textContent = "Добавление записи…";
      const buttons = dialog.querySelectorAll("button");
      buttons.forEach(button => { button.disabled = true; });
      const blockClose = event => event.preventDefault();
      dialog.addEventListener("cancel", blockClose);
      try {
        const name = "voice-" + Date.now() + ".wav";
        const {asset} = await request("import?name=" + encodeURIComponent(name), take, true);
        assets.push(asset);
        library();
        add({id: uid(), kind: "audio", role: "voice", path: asset.path, track, at,
             offset: 0, duration: Math.max(1 / project.fps, snapTime(asset.duration))});
        dialog.close();
      } catch (error) {
        status.textContent = "Ошибка импорта. " + error.message;
      } finally {
        buttons.forEach(button => { button.disabled = false; });
        dialog.removeEventListener("cancel", blockClose);
      }
    };
  }
  registerTool({id: "record", title: "Запись с микрофона", group: "Звук", run});
})();
