# Reel Studio on a phone

The repository includes a standalone Russian-language progressive web app under `mobile/`. It uses local files, runs without the Python renderer and requires no account. Test from the repository root on the same machine.

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory mobile
```

Open `http://127.0.0.1:8765/` in a current browser. Loopback refers to the current device. To install on a phone, serve **only the contents of mobile/** on a private HTTPS origin you control. Use a valid certificate and serve `.mjs` as JavaScript. Open the URL on the phone in Safari or Chrome, then choose **Add to Home Screen** or **Install app**. Reload once while online. The service worker caches the app shell for offline use. Avoid sharing the origin with other apps. This repository does not provision hosting or distribute a native store app.

1. Choose **Добавить видео**. Pick short browser-playable videos with distinct filenames. H.264 MP4 with AAC works well. Each clip starts with the entire image visible.
2. Select a thumbnail and drag **Начало** or **Конец** to trim. Scrub above the thumbnails and tap **Разрезать** to split. **Порядок** moves, duplicates and deletes clips. In **Текст**, add a title to the selected clip. Split it first to display text for only part of its duration.
3. Save a draft from the top-right menu to keep the current edit and files in browser storage on that device. Storage quotas and eviction apply. Keep your originals. Save before closing the app.
4. Choose **Скачать проект JSON**. Transfer that file and the matching original videos to a single folder on your Mac without changing their filenames. The JSON contains edit decisions, text and filenames. It does not embed video. Rename the JSON to `project.json` in a new folder for the commands below.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/timeline.py" check project.json
python3 -B "$S/studio.py" project.json --open
# Save desktop changes and close the editor server before rendering.
python3 -B "$S/timeline.py" render project.json --out take-01
```

The mobile app reopens its own exported JSON via **Открыть проект JSON**. Reselect the originals by name to relink them. Verify content when replacing a file with the same name and length. Mobile projects support sequential video cuts at 30 fps, source sound or mute, fit or crop, and one title per clip. Finish more complex edits and render MP4 or WebM on the Mac. Browser text layout, colors, seeking and playback across cuts may differ from the final output. Keep a separate mobile copy if you edit on desktop.
