# Reel Studio on a phone

The Russian-language web app in `mobile/` edits and records short videos locally. No account or running desktop renderer is required. To try the app from the repository root on the same machine, run

```sh
python3 -m http.server 8765 --bind 127.0.0.1 --directory mobile
```

Open `http://127.0.0.1:8765/` in a current browser. Loopback refers to the current device. To install on a phone, serve **only the contents of mobile/** on a private HTTPS origin you control. Serve `.mjs` as JavaScript. Open the URL in Safari or Chrome, then choose **Add to Home Screen** or **Install app**. Reload once while online. The service worker caches the app shell for offline use. Avoid sharing the origin with other apps. This repository does not provision hosting or distribute a native store app.

## Edit and save a video

1. Choose **Добавить видео** for local videos or **Снять на камеру** for the device capture picker where supported. Use distinct filenames. Try H.264 MP4 with AAC for broad compatibility.
2. Select a thumbnail and drag **Начало** or **Конец** to trim. Scrub above the thumbnails and tap **Разрезать** to split. Choose a vertical, square or horizontal frame. **Заполнить** crops to fill it and **Вписать** shows the whole frame. In **Порядок**, move, duplicate or delete a clip, choose a circle, ellipse or rounded mask, apply a filter, or fade its picture, title and sound in and out. Filters and masks affect only the image. If the browser lacks canvas filters or rounded rectangle support, export the project on a Mac. Blur is decorative and does not guarantee anonymisation.
3. In **Текст**, set a title, size, colour and position per clip. Split the video to time successive captions. In **Звук**, adjust the selected clip's volume and choose an optional local audio file such as WAV, M4A or MP3. For a local voice-over, tap **Записать озвучку**, allow microphone access and record up to 90 seconds in the foreground. Stop to replace the background track with the voice recording, or cancel to discard it. Use **Скачать звук** to keep the mono WAV for desktop handoff. If recording or decoding is unsupported, use an existing recording. Choose the starting point within that file and adjust its level. It plays once from the start of the project and ends with the file or the edit, whichever comes first.
4. Save a draft from the top-right menu before exporting. Each draft stores a separate edit and its video and audio files in browser storage on that device. Use **Мои черновики** to open or delete individual edits, including drafts saved by the earlier app. **Обновить черновик** writes the open draft and **Сохранить как копию** creates a separate copy. Storage quotas and eviction apply. Keep your originals.
5. Tap **Экспорт видео**, select 720p or 1080p and tap **Начать экспорт**. Keep the screen awake and this page in the foreground. Switching away interrupts recording. Preview the result, then tap **Скачать видео** or **Поделиться** where file sharing is available. Save before closing the export dialog.

Export uses canvas capture, Web Audio for sound and the browser's MediaRecorder encoder. It prefers MP4 when supported and otherwise tries WebM. Recording runs in real time, targets 30 fps and holds the output in memory. Long projects or slow devices can exhaust memory, drop frames or add small timing differences at cuts. Try 720p for lower load. Check the result before sharing. Browser codecs and sharing capabilities vary. Use the desktop handoff if recording is unavailable or you need frame-accurate rendering.

## Select a caption source

Open **Текст → Субтитры**. Choose a clip or the audio track and import a UTF-8 SRT timed to that original file. Times are clipped to the selected trim and aligned to the edit at 30 fps. Applying a clip preserves cues outside its range. Applying the background replaces the caption track. Manual titles stay independent. Tap a cue to correct it or clear its text to delete it. Review after trimming or reordering since cue times remain fixed to the timeline. Up to 5,000 cues and 4 MiB per SRT.

## Optional private rendering and transcription

The static app works offline. To use the optional worker, start it from the repository root with a private `REEL_MOBILE_TOKEN` set in the environment. Keep the private jobs directory outside the web root and source control. Use a new, random 24–256 character token and share it only with your own device. Anyone who knows it can start jobs. For example, generate it locally and copy it to the clipboard on your Mac without printing it.

```sh
S="$SKILL_DIR/scripts"
export REEL_MOBILE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
printf '%s' "$REEL_MOBILE_TOKEN" | pbcopy
python3 -B "$S/mobile_server.py" --web mobile --jobs "$HOME/Movies/PrivateReelJobs" --port 8767
```

Open `http://127.0.0.1:8767/` on the same Mac. For a phone use an authenticated, private HTTPS reverse proxy on your own network. Forward the original Host and Origin to loopback, pass Content-Length and add `--origin https://your-private-host.example` to the worker command using the actual address. Serve the app and `/api/mobile/jobs` from the same origin. Keep the token off the URL and clear the clipboard after entering it. No public hosting is included.

A job accepts at most 1 GiB including the project and files. Up to four jobs can be outstanding, with one render or transcription at a time. Use trusted sources only. Keep the Mac running until the queue finishes. A hard shutdown interrupts pending jobs. Previously completed results stay in the private job directory. Transcription requires the [local speech model](edit.md).

Only use a trusted origin. No arbitrary server URLs are accepted. Save a draft first and open **Экспорт видео → Экспорт на своём сервере** or **Текст → Субтитры → Автосубтитры на своём сервере**. Select the speech source, enter the token and review the upload list. The request includes the full project JSON and the full original files, even for trimmed clips. Captions upload only the selected source file with that JSON.

Keep the app open during upload. Once accepted, work continues on the server while the phone sleeps. The app polls one selected job, rechecks when it regains connectivity or visibility and never retries the upload automatically. **Включить уведомления** requests browser notifications for this session. Delivery requires an active page and service worker. Suspended or closed pages cannot check results. No push service is used.

Open **… → Свой сервер и задания**, select a saved job and tap **Проверить**. Re-enter the token after a reload. Browser storage holds job IDs, operation names and caption source filenames, sizes and track IDs. The app does not persist the token. Use **Получить видео → Скачать MP4** or reopen the original draft and apply the transcript to the matching source. Verify the source and transcript before exporting. A file with the same name and size can still contain different material. Removing history on the phone leaves server files in place. Manage those files on the host.

## Optional desktop handoff

For a single file containing source media see [mobile handoff](mobile_handoff.md). For JSON alone, in the top-right menu choose **Скачать проект JSON**. Transfer that file and all original video and audio files to one new folder on your Mac without changing the source filenames. Rename the JSON to `project.json` in that folder and run

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/timeline.py" check project.json
python3 -B "$S/studio.py" project.json --open
# Save desktop changes and close the editor server before rendering.
python3 -B "$S/timeline.py" render project.json --out take-01
```

JSON carries edit decisions and filenames only. Reopen mobile JSON via **Открыть проект JSON**, reselect the video files and link the background file in **Звук**. When files are missing, **Мои черновики → Взять недостающие исходники** lets you reuse matching files from a saved edit after confirmation. Check the contents when replacing files with the same name and length. Mobile projects use a 30 fps timeline with a 1080-pixel short edge independent of phone export resolution. Desktop text layout, colours and timing can differ. Keep a separate mobile copy if you edit on desktop.

## Keep references on the phone

Install the PWA and let it reload online once. On systems offering a [Web Share Target](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest/Reference/share_target), share a video or link to Reel Studio. The active service worker stores the incoming items in local IndexedDB and opens **Референсы**. Use a private origin and keep the worker active. The share action is an HTTP POST to the app origin if that worker is missing. Configure the host to reject POSTs to `receive-reference`.

If the system does not list the app, use **… → Референсы** to paste an HTTPS link or select up to five videos totalling 512 MiB per import. Links from Instagram, TikTok and YouTube are bookmarks. There is no remote player, scraping or downloading. Tap **Добавить свою копию видео** on a bookmark to create a linked local video entry. Preview it, add it to the timeline, or download the original for desktop [style matching](stylematch.md). Use only authorised footage. References are kept separately from project drafts and can be removed individually. Browser quotas and eviction apply.
