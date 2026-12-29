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
- **Экспорт** renders the current state to `exports/<timestamp>/`. Save changes separately to update the open project. **Скачать** becomes available on success. Use the [command line](timeline.md) for WebM and dialogue ducking. Browser preview is approximate for fonts, transparency, effects and audio gain above 100%. Check the final export.
