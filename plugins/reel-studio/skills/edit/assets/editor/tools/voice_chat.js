(() => {
  "use strict";
  // Share the silent input processor with timeline voice-over recording.
  const recorder = new URL("record.js", document.currentScript.src);
  const limit = 20;

  async function microphone(context, receive) {
    if (context.audioWorklet) {
      try {
        await context.audioWorklet.addModule(recorder.href);
        const node = new AudioWorkletNode(context, "reel-voice-input",
          {channelCount: 1, channelCountMode: "explicit"});
        node.port.onmessage = event => receive(event.data);
        return node;
      } catch (error) {
        if (!context.createScriptProcessor || context.state === "closed") throw error;
      }
    }
    const node = context.createScriptProcessor(2048, 1, 1);
    node.onaudioprocess = event => receive(event.inputBuffer.getChannelData(0));
    return node;
  }

  function encode(samples) {
    const bytes = new Uint8Array(samples.length * 2);
    const view = new DataView(bytes.buffer);
    for (let i = 0; i < samples.length; i++) {
      const sample = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(2 * i, Math.round(sample * (sample < 0 ? 32768 : 32767)), true);
    }
    let raw = "";
    for (let i = 0; i < bytes.length; i += 8192)
      raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
    return btoa(raw);
  }

  function release(take) {
    clearTimeout(take.timer);
    take.stream?.getTracks().forEach(track => {
      track.onended = null;
      track.stop();
    });
    take.node?.port?.close();
    take.node?.disconnect();
    take.context?.close().catch(() => {});
    take.context = take.node = take.stream = take.samples = null;
  }

  document.addEventListener("reel:chat-open", event => {
    const {dialog, prompt, ask, send, busy, lastPrompt, cancelPending} = event.detail;
    const tools = document.createElement("div");
    tools.className = "chatIdeas";
    tools.innerHTML = `
      <button type="button" class="active" data-mic>Диктовать</button>
      <label><select aria-label="Язык диктовки">
        <option value="ru">Русский</option><option value="en">English</option><option value="auto">Авто</option>
      </select></label>
      <button type="button" data-discard hidden>Отменить диктовку</button>
      <button type="button" data-revise>Изменить запрос</button>`;
    const mic = tools.querySelector("[data-mic]"), language = tools.querySelector("select");
    const discard = tools.querySelector("[data-discard]"), revise = tools.querySelector("[data-revise]");
    const status = document.createElement("div"), replace = document.createElement("button");
    status.className = "tool-note";
    status.setAttribute("role", "status");
    prompt.after(tools, status);
    replace.className = "primary";
    replace.textContent = "Заменить запрос";
    ask.before(replace);
    let active;

    function refresh() {
      replace.hidden = !busy();
      revise.hidden = !!active || !lastPrompt();
      language.disabled = !!active;
      discard.hidden = !active;
      mic.disabled = !!active && !active.samples;
      mic.textContent = active?.samples ? "Остановить" : "Диктовать";
    }
    function cancel(message = "") {
      if (active) release(active);
      active = null;
      status.textContent = message;
      refresh();
    }
    revise.onclick = () => {
      const previous = lastPrompt();
      if (!previous || active) return;
      if (prompt.value.trim()) {
        status.textContent = "Для возврата к прошлому запросу сначала очистите черновик.";
        return;
      }
      cancelPending();
      prompt.value = previous;
      prompt.focus();
      prompt.select();
      status.textContent = "Исправьте запрос целиком и отправьте ещё раз.";
    };
    replace.onclick = () => {
      const text = prompt.value.trim();
      if (text && busy()) return send(text);
      if (!text) {
        prompt.focus();
        status.textContent = "Введите уточнённую команду целиком.";
      }
    };
    prompt.addEventListener("keydown", e => {
      if (e.key === "Enter" && !e.shiftKey && busy()) {
        e.preventDefault();
        e.stopImmediatePropagation();
        if (!e.isComposing) replace.click();
      }
    }, true);

    async function finish(take) {
      if (take !== active || !take.samples) return;
      const {samples, count, rate} = take;
      release(take);
      if (count < rate / 4) return cancel("Слишком короткая запись. Повторите команду.");
      refresh();
      status.textContent = "Распознаю речь на этом Mac…";
      try {
        const {text} = await request("tool/voice_chat", {
          project, pcm: encode(samples.subarray(0, count)), rate, language: language.value
        });
        if (take !== active || !dialog.open) return;
        const draft = [prompt.value.trimEnd(), text].filter(Boolean).join(" ");
        if (draft.length > prompt.maxLength) return cancel("Сократите запрос и повторите диктовку.");
        active = null;
        if (take.replacing) cancelPending();
        prompt.value = draft;
        prompt.focus();
        refresh();
        status.textContent = "Проверьте распознанный текст перед отправкой.";
      } catch (error) {
        if (take === active) cancel(error.message);
      }
    }

    mic.onclick = async () => {
      if (active) return finish(active);
      const Context = window.AudioContext || window.webkitAudioContext;
      if (!Context || !navigator.mediaDevices?.getUserMedia)
        return cancel("Для диктовки откройте локальный редактор в Safari или Chrome.");
      const take = active = {count: 0, replacing: busy() || !!dialog.querySelector(".chatReview")};
      refresh();
      status.textContent = "Разрешите доступ к микрофону…";
      try {
        const context = take.context = new Context();
        take.rate = context.sampleRate;
        const receive = block => {
          if (take !== active || !take.samples) return;
          const chunk = block.subarray(0, take.samples.length - take.count);
          take.samples.set(chunk, take.count);
          take.count += chunk.length;
          if (take.count === take.samples.length) finish(take);
        };
        const permission = navigator.mediaDevices.getUserMedia({audio: true, video: false}).then(stream => {
          if (take !== active || !dialog.open) stream.getTracks().forEach(track => track.stop());
          else take.stream = stream;
        });
        const [, node] = await Promise.all([context.resume(), microphone(context, receive), permission]);
        if (take !== active || !dialog.open) return;
        take.node = node;
        take.samples = new Float32Array(take.rate * limit);
        const interrupted = () => {
          if (take === active && take.samples) cancel("Запись прервана.");
        };
        take.stream.getAudioTracks().forEach(track => { track.onended = interrupted; });
        node.onprocessorerror = interrupted;
        context.createMediaStreamSource(take.stream).connect(node);
        node.connect(context.destination);
        take.timer = setTimeout(() => finish(take), limit * 1000);
        refresh();
        status.textContent = "Идёт запись · до 20 секунд";
      } catch (error) {
        if (take === active) cancel(error.name === "NotAllowedError"
          ? "Разрешите доступ к микрофону в браузере и настройках системы."
          : "Не удалось подключить микрофон. Проверьте устройство.");
      }
    };

    discard.onclick = () => cancel("Диктовка отменена.");
    const hide = e => {
      if (active && (document.hidden || e.type === "pagehide")) discard.onclick();
    };
    const update = e => {
      if (e.detail.dialog !== dialog) return;
      if (e.detail.busy || !lastPrompt()) cancel();
      else refresh();
    };
    document.addEventListener("reel:chat-busy", update);
    document.addEventListener("visibilitychange", hide);
    window.addEventListener("pagehide", hide);
    dialog.addEventListener("close", () => {
      cancel();
      document.removeEventListener("reel:chat-busy", update);
      document.removeEventListener("visibilitychange", hide);
      window.removeEventListener("pagehide", hide);
    }, {once: true});
    refresh();
  });
})();
