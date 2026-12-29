# Reel Studio on a phone

The Russian-language web app in `mobile/` edits and records short videos locally. No account or running desktop renderer is required. To try the app from the repository root on the same machine, run

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory mobile
```

Open `http://127.0.0.1:8765/` in a current browser. Loopback refers to the current device. To install on a phone, serve **only the contents of mobile/** on a private HTTPS origin you control. Serve `.mjs` as JavaScript. Open the URL in Safari or Chrome, then choose **Add to Home Screen** or **Install app**. Reload once while online. The service worker caches the app shell for offline use. Avoid sharing the origin with other apps. This repository does not provision hosting or distribute a native store app.

## Edit and save a video

1. Choose **Добавить видео** for local videos or **Снять на камеру** for the device capture picker where supported. Use distinct filenames. Try H.264 MP4 with AAC for broad compatibility.
2. Select a thumbnail and drag **Начало** or **Конец** to trim. Scrub above the thumbnails and tap **Разрезать** to split. Choose a vertical, square or horizontal frame. **Заполнить** crops to fill it and **Вписать** shows the whole frame. In **Порядок**, move, duplicate or delete a clip or fade its picture, title and sound in and out.
3. In **Текст**, set a title, size, colour and position per clip. Split the video to time successive captions. In **Звук**, adjust the selected clip's volume and choose an optional local audio file such as WAV, M4A or MP3. Choose the starting point within that file and adjust its level. It plays once from the start of the project and ends with the file or the edit, whichever comes first.
4. Save a draft from the top-right menu before exporting. This stores one edit and its video and audio files in browser storage on that device. Storage quotas and eviction apply. Keep your originals.
5. Tap **Экспорт видео**, select 720p or 1080p and tap **Начать экспорт**. Keep the screen awake and this page in the foreground. Switching away interrupts recording. Preview the result, then tap **Скачать видео** or **Поделиться** where file sharing is available. Save before closing the export dialog.

Export uses canvas capture, Web Audio for sound and the browser's MediaRecorder encoder. It prefers MP4 when supported and otherwise tries WebM. Recording runs in real time, targets 30 fps and holds the output in memory. Long projects or slow devices can exhaust memory, drop frames or add small timing differences at cuts. Try 720p for lower load. Check the result before sharing. Browser codecs and sharing capabilities vary. Use the desktop handoff if recording is unavailable or you need frame-accurate rendering.

## Optional desktop handoff

In the top-right menu choose **Скачать проект JSON**. Transfer that file and all original video and audio files to one new folder on your Mac without changing the source filenames. Rename the JSON to `project.json` in that folder and run

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/timeline.py" check project.json
python3 -B "$S/studio.py" project.json --open
# Save desktop changes and close the editor server before rendering.
python3 -B "$S/timeline.py" render project.json --out take-01
```

JSON carries edit decisions and filenames only. Reopen mobile JSON via **Открыть проект JSON**, reselect the video files and link the background file in **Звук**. Check the contents when replacing files with the same name and length. Mobile projects use a 30 fps timeline with a 1080-pixel short edge independent of phone export resolution. Desktop text layout, colours and timing can differ. Keep a separate mobile copy if you edit on desktop.
