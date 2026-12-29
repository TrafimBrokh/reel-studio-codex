# The local visual editor

Open a [v2 project](timeline.md) on the user's Mac. From the project directory run the following command and keep the process alive until editing is done.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" marketing/reels/intro/project.json --open
```

- Leave off `--open` to print the local URL and open it manually. Use only on the same Mac. Each start uses a new private session URL. Keep it out of public logs and Git. Stop the process with Ctrl+C after saving and finishing exports.
- Add `--asset extra.mov` for a local file that is available to insert without an initial timeline entry. Repeat for more files. Add `--index path/to/index` to load a prepared [scene index](scenes.md) in **Сцены**. The server reads referenced media. Open trusted files only.
- **Медиа** lists available files. Drag a clip to a track or use the plus button. Drop additional media into the library to copy it under `.reel-studio/<project filename>/` beside the project. Preserve this hidden directory with the project.
- Drag clips between tracks and drag their edges to trim. Tracks start at 1 on screen and at 0 in JSON. Select a clip before moving it on the canvas. **Параметры** controls position, speed, volume, effects and masks where applicable. Use **Ключ** at the playhead to add a keyframe. Move to a second time and change the transform to animate.
- Space toggles playback. Left and right move one frame, Shift with an arrow moves one second. S splits, T adds text, Delete removes the selection. Cmd+D duplicates, Cmd+Z undoes, Shift+Cmd+Z redoes. Track locks and undo history apply to the current session.
- Use **Сохранить** or Cmd+S to write the project. The most recent previous version is in `.reel-studio/<project filename>/previous.json`. If another program changed the project, check both revisions before reopening.
- **Экспорт** renders the current state to `exports/<timestamp>/`. Save changes separately to update the open project. **Скачать** becomes available on success. For WebM use **Экспорт с настройками**. For dialogue ducking use the [command line](timeline.md). Browser preview is approximate for fonts, transparency, effects and audio gain above 100%. Check the final export.

## More controls

- Deselect clips to see **Частота** in project settings. Choose 24, 25, 30, 50 or 60 fps. Check short cuts after changing the frame grid.
- In **Сцены**, type to filter the index. Press Enter or **Найти по смыслу** for [local CLIP search](semantic.md) after setup. Try a short English phrase. Confirm the full shot in motion.
- Use **Микшер** to rename tracks, group them by name, set levels, mute, solo or hide. Hiding picture and muting sound are independent. In **Звуки**, select a [local effect](sfx.md) to put it at the playhead.
- Press M to add a marker for a revision or a [sound cue](sound_cue.md). Markers appear in the export report.
- Open **История версий** to name a snapshot or load an earlier edit. Check it before saving. Cmd+Z undoes the load and Cmd+S saves the new state. Keep source media and [version history](versions.md) together.

## Tools, chat and ranges

Open **Инструменты** with Option+T. Select a clip and position the playhead before opening [**Чат**](tool_chat.md). Try **Приблизь на 20%** and inspect the proposal. Choose **Применить** to edit and Cmd+Z to undo. Typed commands work offline. Free-form model suggestions require local Ollama. Frame sharing is a separate choice.

Set the start with **I** and the end with **O**, Shift-drag the ruler or choose **Отрезок**. Press Esc to clear. Check the highlighted range before a [ripple edit](ripple.md). For a [partial export](export-range.md), open **Инструменты → Проект → Экспорт с настройками** and confirm the times and [encoding settings](export-settings.md). The regular **Экспорт** button always renders the entire timeline.

New video imports start [scene analysis](describe.md) in the background. For clips already in the project use a prepared index. Keep the hidden project folder with generated assets such as recorded audio, vectors and tracked masks.
Once [speech recognition](edit.md) is installed, newly indexed imports also get word timings. In **Сцены** type a quote and choose **Найти фразу в речи** or press Shift+Enter. Add a result to insert just those words, even across a scene boundary. Without the speech model, visual indexing still works. For optional [action analysis](shot-actions.md) set `REEL_STUDIO_LOCAL_VLM` to a trusted local-only Ollama vision model before launching Studio. This explicitly enables frame analysis for imports on that Mac.

## Smooth previews

For compatible H.264 MP4 above 720p, a background worker prepares a temporary preview that fits in 1280×720 or 720×1280. Smaller clips stay at their native resolution. Use **Инструменты → Проект → Качество предпросмотра** to check originals. The first seek can wait for encoding. To skip optional proxies entirely launch with `REEL_PREVIEW=original`. Other codecs still use a conversion where required by the browser. The saved project and final export always reference the source files.
