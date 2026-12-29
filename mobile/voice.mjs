// WAV travels with the edit even if the recorder produces WebM or fragmented MP4.
export function voiceFile(buffer) {
  const {length, sampleRate} = buffer;
  const samples = buffer.getChannelData(0);
  const bytes = new ArrayBuffer(44 + 2 * length), view = new DataView(bytes);
  const tag = (at, text) => [...text].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  const u32 = (at, value) => view.setUint32(at, value, true);
  const u16 = (at, value) => view.setUint16(at, value, true);
  tag(0,'RIFF'); u32(4,bytes.byteLength - 8); tag(8,'WAVEfmt ');
  u32(16,16); u16(20,1); u16(22,1); u32(24,sampleRate);
  u32(28,sampleRate * 2); u16(32,2); u16(34,16);
  tag(36,'data'); u32(40,length * 2);
  for (let i=0; i<length; i++) {
    const value = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(44 + i*2, value * (value < 0 ? 32768 : 32767), true);
  }
  return new File([bytes], 'voice-' + Date.now() + '.wav', {type:'audio/wav'});
}

export function setupVoice(stop, add, getBed, notice) {
  const $ = id => document.getElementById(id);
  const dialog = $('voiceDialog'), status = $('voiceStatus');
  let session;
  const release = stream => stream?.getTracks().forEach(track => track.stop());
  function finish(discard) {
    const state = session;
    if (!state) return;
    if (discard) {
      session = null;
      dialog.close();
    }
    clearInterval(state.timer);
    if (state.recorder?.state === 'recording') state.recorder.stop();
    release(state.stream);
    $('voiceDone').disabled = true;
  }
  $('voiceDone').onclick = () => finish(false);
  $('voiceCancel').onclick = () => finish(true);
  dialog.oncancel = () => finish(true);
  document.addEventListener('visibilitychange', () => { if (document.hidden) finish(true); });
  $('voice').onclick = async () => {
    stop();
    const Context = globalThis.AudioContext || globalThis.webkitAudioContext;
    if (!navigator.mediaDevices?.getUserMedia || !globalThis.MediaRecorder || !Context)
      return notice('Микрофон недоступен. Откройте приложение по HTTPS или добавьте готовый файл.');
    if (getBed() && !confirm('Готовая озвучка заменит текущий фон. Начать запись?')) return;
    const state = session = {};
    $('voiceDone').disabled = true;
    status.textContent = 'Разрешите доступ к микрофону…';
    dialog.showModal();
    try {
      state.stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}});
      if (session !== state) return release(state.stream);
      const recorder = state.recorder = new MediaRecorder(state.stream);
      const chunks = [];
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => {
        if (session === state) { finish(true); notice('Запись прервана.'); }
      };
      recorder.onstop = async () => {
        clearInterval(state.timer);
        release(state.stream);
        if (session !== state) return;
        status.textContent = 'Подготовка звука…';
        $('voiceDone').disabled = true;
        let context;
        try {
          context = new Context();
          const buffer = await context.decodeAudioData(await new Blob(chunks).arrayBuffer());
          if (session !== state) return;
          const file = voiceFile(buffer);
          session = null;
          dialog.close();
          document.body.inert = true;
          try { await add([file], true, true); } finally { document.body.inert = false; }
        } catch {
          if (session === state) { finish(true); notice('Не удалось прочитать запись. Добавьте аудиофайл.'); }
        } finally { context?.close().catch(() => {}); }
      };
      recorder.start();
      const start = Date.now();
      status.textContent = 'Идёт запись…';
      $('voiceDone').disabled = false;
      state.timer = setInterval(() => {
        const elapsed = Math.floor((Date.now() - start) / 1000);
        status.textContent = 'Идёт запись · ' + elapsed + ' / 90 с';
        if (elapsed >= 90) finish(false);
      }, 250);
    } catch {
      if (session === state) { finish(true); notice('Проверьте доступ к микрофону и повторите запись.'); }
    }
  };
}
