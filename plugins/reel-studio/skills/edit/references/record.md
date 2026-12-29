# Record a voice take at the playhead

Open an existing v2 project with the local editor.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" "My project/project.json" --open
```

In Safari or Chrome, position the playhead, then choose **Инструменты → Звук → Запись с микрофона**. Playback pauses. **Записать** requests microphone access. Watch the level meter, speak, click **Остановить**, and listen to the take. Closing the dialog or starting another take discards the unconfirmed audio. Switching tabs stops active recording.

**Добавить на таймлайн** imports a mono 48 kHz, 16-bit PCM WAV through the local editor and adds one voice clip on an empty unlocked track. The start and duration snap to project frames. Save the project to keep the edit. Undo removes the clip while the imported WAV remains in the project library under `.reel-studio/`.

Each take is limited to five minutes and must span at least one frame. Recording uses the browser's default input and requires [browser and OS permission](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia). The timeline stays paused during capture. There is no live monitoring or latency correction.
