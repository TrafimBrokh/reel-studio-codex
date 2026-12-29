# Dictate a chat command and revise it

Use the Mac editor with FFmpeg and the local multilingual Whisper base model. The setup command downloads the speech dependencies and model once. Skip it if speech is already installed.

```sh
S="$SKILL_DIR/scripts"
sh "$S/setup-speech.sh"
python3 -B "$S/studio.py" "My project/project.json" --open
```

Open **Чат** in Safari or Chrome. Choose Russian, English or automatic language detection. Click **Диктовать**, allow microphone access and say `выключи звук` or `mute clip`. Click **Остановить**. Check the text appended to your draft. Short commands and numbers can be misheard. Edit it and press **Отправить**. Review the proposed changes before **Применить**.

While the assistant is thinking, send a complete revised command via **Заменить запрос** or Enter. To edit the last request, empty your draft and click **Изменить запрос**. This recalls the text and discards the pending proposal. Successful dictation during a pending request or proposal also discards it and waits for you to send the new text. Older responses cannot apply edits. Already applied edits stay in place until you undo them.

Each recording lasts 0.25–20 seconds. Audio goes to the local editor only. The recognizer uses temporary files, cleans them up after processing and adds nothing to the media library. **Отменить диктовку**, switching tabs or closing chat stops capture and ignores any late transcript. Recognition already in progress may continue locally for up to a minute. Only one recording can be transcribed at a time. See [chat commands](tool_chat.md) for supported wording and optional model settings.
