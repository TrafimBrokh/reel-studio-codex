# Reel Studio for Codex

[Website](https://reel-studio-codex.trafim-brokh.chatgpt.site/) · [Gallery](https://reel-studio-codex.trafim-brokh.chatgpt.site/#gallery) · [Before and after demo](site/media/review-demo.mp4) · [![Reel Studio checks](https://github.com/TrafimBrokh/reel-studio-codex/actions/workflows/checks.yml/badge.svg?branch=main)](https://github.com/TrafimBrokh/reel-studio-codex/actions/workflows/checks.yml)

[Русская версия](README.ru.md) · [Timeline format](plugins/reel-studio/skills/edit/references/timeline.md) · [Editor controls](plugins/reel-studio/skills/edit/references/studio.md) · [MIT](LICENSE)

Turn a folder of clips into an editable short video on macOS. Ask Codex to make the first cut, adjust the layers in a browser and export the same project from the command line. The editor and renderer run locally. You can also use them without Codex.

![Three frames from Wild North showing a lake at dawn, a balloon crossing the mountains and a lighthouse at night](docs/wild-north.jpg)

*Wild North* is a ten-second, four-track sample. The [generator](demo/make_demo.py) draws the scenes and creates the sound of waves on your Mac. Titles, motion and timing remain editable.

## Try it on a Mac

For the desktop editor and renderer, use macOS 14 or newer, Xcode Command Line Tools with Swift, Python 3.9+ and FFmpeg with ffprobe, libx264 and AAC. WebM and transparent browser previews also use libvpx-vp9 and libopus. Development and testing took place on Apple silicon.

If needed, install the command line tools with `xcode-select --install` and FFmpeg with `brew install ffmpeg`. Once those are available, run the following in Terminal.

```sh
git clone https://github.com/TrafimBrokh/reel-studio-codex.git
cd reel-studio-codex
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install 'Pillow>=9.1'
./Reel-Studio.command
```

The launcher builds the sample once in `work/wild-north/`. You can then double-click `Reel-Studio.command` in Finder. Use `./Reel-Studio.command --new` for an empty project or pass the path to an existing `project.json`. Keep the terminal running while you edit.

Run `./Reel-Studio.command --showcase` for a [second project](demo/make_showcase.py) with two moving transitions, markers, mixer groups and a timed sound effect at 25 fps. The film burn includes a bright flash.

The interface is in Russian. Drop files into **Медиа** (Media), drag them onto tracks and press Space to preview. **Сохранить** (Cmd+S) saves your changes. **Экспорт** renders the current timeline to a fresh folder under `exports/` beside the project. Check the exported MP4 for final color, text, transparency and audio levels.

## Install the Codex plugin

Use a Codex CLI with plugin support. From the repository root, register the local marketplace and install the plugin with all fourteen skills.

```sh
codex plugin marketplace add "$PWD"
codex plugin add reel-studio@reel-studio-local
```

To update an existing installation, update your local checkout and rerun `codex plugin add reel-studio@reel-studio-local`.

Open a new Codex thread in your footage folder. Make sure the Python interpreter used there has Pillow installed. If you followed the setup above, you can tell Codex to use the checkout’s `.venv/bin/python3`.

> $reel-studio:edit Cut long pauses from interview.mov and retime my transcript.srt. Find close-ups of the phone in demo.mp4, mute those inserts and open the 9:16 timeline for review.

For offline transcription, run `sh plugins/reel-studio/skills/edit/scripts/setup-speech.sh` once. It uses a separate Python 3.10+ environment and downloads the multilingual Whisper base model. Set `PYTHON` to select an interpreter, preferably Python 3.12. Skip this step when using existing subtitles.

## Reel Studio 10.0 · Editing by ear

Try this in Codex with a recording that contains two readings of the same line.

> $reel-studio:producer Pick the more expressive reading. Match the first five seconds to my speech and the movement in the shot. Animate the two numbers as I say them. Show me what you would change after reviewing the export as a tutorial.

[Follow the six editing steps](docs/production.md#editing-quality). Vocal delivery and musical mood are estimates from sound. Only index local tracks you have permission to use. Review criteria are available offline. Sending video to Gemini and applying a proposed recut each need separate approval.

## Reel Studio 9.0 · A library for your next episode

Use [Library](plugins/reel-studio/skills/edit/references/production_library.md) to create a private channel. Index selected original clips, save observations with sources and compare your posts at the same age. A new episode retrieves related scripts, visual evidence, previous fixes and approved preferences. The [255 bilingual examples](plugins/reel-studio/skills/edit/references/hook-examples.md) are original writing prompts. Performance comparisons use your own measurements.

> $reel-studio:library Set up a local channel with project roles. Use my authorised post export and the silent originals I selected. Save the findings, show which shots prove each line and use them in the next brief.

The four optional [project roles](plugins/reel-studio/skills/edit/references/channel_workspace.md) handle production, research, cataloguing and review during Codex sessions. Nothing watches your folders in the background. The library stays local. Review the story cut before adding graphics and check the exported result before sharing it.

## From first line to delivery

Ask [Producer](plugins/reel-studio/skills/producer/SKILL.md) to handle a short, or call [one of fourteen skills](docs/production.md) at the point where you need it.

> $reel-studio:producer Make a 30-second pour-over tutorial from my takes. Show me the story cut first. After approval, time the diagram to my explanation, inspect the rendered video, and prepare three covers and publication drafts. Keep everything local.

- **Plan.** Compare [breakout posts with typical ones](plugins/reel-studio/skills/edit/references/competitors.md). Write [five opening options and a shoot sheet](plugins/reel-studio/skills/edit/references/screenplay.md). Reuse [approved preferences](plugins/reel-studio/skills/edit/references/director_memory.md) for a named channel.
- **Edit.** Find [supporting footage](plugins/reel-studio/skills/sourcing/SKILL.md) and add a [chart, diagram, comparison, walkthrough or infographic](plugins/reel-studio/skills/edit/references/hyperframes.md). Keep captions above the animation.
- **Review.** Inspect [four frames per second for the first eight seconds](plugins/reel-studio/skills/edit/references/opening_review.md), then up to one per second. An optional [Gemini review](plugins/reel-studio/skills/edit/references/gemini_review.md) can compare individual spoken lines with the picture and sound. Approve sending the movie and the lines separately. API charges may apply.
- **Deliver.** Compare [three covers](plugins/reel-studio/skills/edit/references/covers.md) at phone size and prepare [drafts and tentative reminders](plugins/reel-studio/skills/edit/references/publish_kit.md) for Instagram Reels, TikTok and YouTube Shorts. No automatic posting.

## Reel Studio 7.0 · Producer

> $reel-studio:producer Make a 30-second vertical short from the recordings in this folder. Let me hear the clean cut first. After approval, illustrate the main figure with HyperFrames, check the export and show me the changes.

1. [Producer](plugins/reel-studio/skills/producer/SKILL.md) reads the [brand brief](plugins/reel-studio/skills/edit/assets/brand.example.md), plans the script and uses the actual takes. Review the [clean cut](plugins/reel-studio/skills/edit/references/producer.md) and its source timecodes. To delegate editorial choices, say so in the prompt.
2. Keep the approved dialogue while adding cutaways and captions. [HyperFrames](plugins/reel-studio/skills/edit/references/hyperframes.md) renders editable title and progress cards as silent vertical MP4 inserts. For local rendering install Node 22.19+, npm and Chrome, then run `python3 -B plugins/reel-studio/skills/edit/scripts/hyperframes.py setup` once. [Remotion](plugins/reel-studio/skills/edit/references/motion.md) remains available for transparent graphics.
3. After export, open `review.md`, inspect the [frame map](plugins/reel-studio/skills/edit/references/producer_frames.md) and listen at the marked cuts. Review any automatic repairs in a separate copy. Use `--compare` on a subsequent delivery of the same cut to compare technical warnings.
4. For an optional [Gemini review](plugins/reel-studio/skills/edit/references/gemini_review.md), open [Connect-Gemini.command](Connect-Gemini.command) and paste your [Google AI Studio key](https://aistudio.google.com/apikey) into the native window. It checks model access without sending media and stores the key in macOS Keychain. Alternatively, set `GEMINI_API_KEY` in the server environment. Choose **Разобрать весь ролик в Google Gemini** in the [review panel](plugins/reel-studio/skills/edit/references/studio_review.md). Confirm only if the selected export, including speech and visible text, may go to Google. API charges may apply. Every new upload requires a separate decision. Without a key, local checks and the frame map remain available.

## Reel Studio 6.0

Open **Инструменты → Проект → Проверка ролика** in the editor, or choose **Проверить** after a full export. Click a finding to seek the player. Compare both cuts and select **Применить к монтажу** to apply the verified changes. Use **⌘Z** to undo them together. Save separately.

> $reel-studio:edit Inspect the finished video, fix clipped titles in a separate project and show me what changed. Review the pace of the first ten seconds.

- The [review panel](plugins/reel-studio/skills/edit/references/studio_review.md) and [combined command](plugins/reel-studio/skills/edit/references/film_review.md) provide timecoded notes and save a local HTML and JSON report.
- [Frame inspection](plugins/reel-studio/skills/edit/references/visual_qa.md) flags potential flashes, freezes, blown highlights, black frames and title defects. [Apple Vision](plugins/reel-studio/skills/edit/references/face_review.md) checks face and text overlap. [Automatic repair](plugins/reel-studio/skills/edit/references/visual_repair.md) can move simple titles or fill a tiny picture gap, then render and check a copy. Review flagged moments before delivery.
- [Director notes](plugins/reel-studio/skills/edit/references/film_director.md) estimate pace, composition and mood from the picture and sound. For [observed retention](plugins/reel-studio/skills/edit/references/retention.md), import measurements for that exact cut. An optional [local Ollama vision model](plugins/reel-studio/skills/edit/references/film_vision.md) can comment on selected frames.
- Watch the [gallery](https://reel-studio-codex.trafim-brokh.chatgpt.site/#gallery) and open the generator behind each film. [Rebuild the examples](docs/showcase.md) or inspect the [GitHub Actions checks](docs/checks.md) that run for changes to `main`.

```sh
S=plugins/reel-studio/skills/edit/scripts
python3 -B "$S/film_review.py" "edit/export/export.mp4" \
  --project "edit/project.json" --fix --out "review/first"
```

## Reel Studio 5.0

In the editor chat, choose **Диктовать** or type `animate title "Start" from the right at 1s for 3s`. Review the timing and click **Применить**. Try `move 1,3 to 5s` for a group edit. Use **⌘Z** to undo. Install local Whisper as described above for dictation and automatic transcription.

> $reel-studio:edit Make a first cut of my interview. Keep complete answers in order, exclude "sponsor" and end with a shot of the lighthouse from shots/. Save the project and MP4, then check the result against the brief.

### 27 features in version 5

The guides explain where each workflow runs and how to start it. The last column links to individual GitHub changes.

| # | Guides | What you can do | PRs |
|---|---|---|---|
| 1 | [Voice edits](plugins/reel-studio/skills/edit/references/voice_chat.md) | Dictate a Russian or English command with local Whisper. Replace pending instructions and review the new proposal. | [#148](https://github.com/TrafimBrokh/reel-studio-codex/pull/148) [#154](https://github.com/TrafimBrokh/reel-studio-codex/pull/154) |
| 2 | [Task centre](plugins/reel-studio/skills/edit/references/tool_tasks.md) · [Jobs](plugins/reel-studio/skills/edit/references/task_run.md) | Schedule a check, captions or export. Respond to alerts, reschedule and retry while the Mac and editor server run. | [#129](https://github.com/TrafimBrokh/reel-studio-codex/pull/129) [#168](https://github.com/TrafimBrokh/reel-studio-codex/pull/168) [#178](https://github.com/TrafimBrokh/reel-studio-codex/pull/178) |
| 3 | [Photos search](plugins/reel-studio/skills/edit/references/photo_search.md) | On iPhone, allow access to selected videos. Search labels and text in up to three frames per clip, then choose a result. | [#144](https://github.com/TrafimBrokh/reel-studio-codex/pull/144) |
| 4 | [References](plugins/reel-studio/skills/edit/references/reference_import.md) · [iOS](plugins/reel-studio/skills/edit/references/ios_share.md) · [Android](plugins/reel-studio/skills/edit/references/android_share.md) | Save a reference in chat or via a share sheet. Social links are bookmarks. Pair one with an authorized file to analyze style. | [#119](https://github.com/TrafimBrokh/reel-studio-codex/pull/119) [#163](https://github.com/TrafimBrokh/reel-studio-codex/pull/163) [#165](https://github.com/TrafimBrokh/reel-studio-codex/pull/165) [#193](https://github.com/TrafimBrokh/reel-studio-codex/pull/193) |
| 5 | [Speaker switching](plugins/reel-studio/skills/edit/references/multicam.md) | Sync cameras, assign a view to each speaker and check automatic switches, especially during overlapping speech. | [#132](https://github.com/TrafimBrokh/reel-studio-codex/pull/132) |
| 6 | [Accounts and replies](plugins/reel-studio/skills/edit/references/accounts.md) | Switch profiles, restrict actions and review recipients and replies. Obtain and renew OAuth tokens separately. | [#177](https://github.com/TrafimBrokh/reel-studio-codex/pull/177) [#188](https://github.com/TrafimBrokh/reel-studio-codex/pull/188) |
| 7 | [Brief report](plugins/reel-studio/skills/edit/references/brief_report.md) | Compare project and export with the brief. See assumptions, missing shots and unresolved instructions. Stock imports require approval. | [#135](https://github.com/TrafimBrokh/reel-studio-codex/pull/135) [#173](https://github.com/TrafimBrokh/reel-studio-codex/pull/173) [#182](https://github.com/TrafimBrokh/reel-studio-codex/pull/182) [#198](https://github.com/TrafimBrokh/reel-studio-codex/pull/198) |
| 8 | [Timeline chat](plugins/reel-studio/skills/edit/references/tool_chat.md) | Search words and scenes. Select, trim and move clips together. A local model can propose up to 64 actions. | [#151](https://github.com/TrafimBrokh/reel-studio-codex/pull/151) |
| 9 | [Quote and action search](plugins/reel-studio/skills/edit/references/shot-actions.md) | Index speech and pictures on import. Match a phrase with an action and insert the result at word boundaries. | [#146](https://github.com/TrafimBrokh/reel-studio-codex/pull/146) [#164](https://github.com/TrafimBrokh/reel-studio-codex/pull/164) |
| 10 | [First cut](plugins/reel-studio/skills/edit/references/auto_edit.md) | Use recordings or timed subtitles to select takes and passages in source order. Add cutaways and request a closing shot. | [#156](https://github.com/TrafimBrokh/reel-studio-codex/pull/156) [#199](https://github.com/TrafimBrokh/reel-studio-codex/pull/199) |
| 11 | [Style](plugins/reel-studio/skills/edit/references/tool_references.md) · [Moment](plugins/reel-studio/skills/edit/references/reference_moment.md) · [Font](plugins/reel-studio/skills/edit/references/title_style.md) | Choose an instant or interval and approximate a title or transition. Keep your original duration. | [#122](https://github.com/TrafimBrokh/reel-studio-codex/pull/122) [#143](https://github.com/TrafimBrokh/reel-studio-codex/pull/143) [#158](https://github.com/TrafimBrokh/reel-studio-codex/pull/158) [#179](https://github.com/TrafimBrokh/reel-studio-codex/pull/179) |
| 12 | [Channel preferences](plugins/reel-studio/skills/edit/references/profiles.md) | Store favorite creators and styling per channel. Opt in to learning on save and applying defaults to new clips. | [#142](https://github.com/TrafimBrokh/reel-studio-codex/pull/142) [#157](https://github.com/TrafimBrokh/reel-studio-codex/pull/157) |
| 13 | [Motion in chat](plugins/reel-studio/skills/edit/references/motion_chat.md) | Add a title and logo. Change text, timing, color and motion in follow-up commands. Keep both layers editable. | [#152](https://github.com/TrafimBrokh/reel-studio-codex/pull/152) |
| 14 | [Word editor](plugins/reel-studio/skills/edit/references/word-editor.md) | Retime and correct words, split phrases, preview highlights and load your own TTF or OTF fonts. | [#125](https://github.com/TrafimBrokh/reel-studio-codex/pull/125) [#150](https://github.com/TrafimBrokh/reel-studio-codex/pull/150) [#169](https://github.com/TrafimBrokh/reel-studio-codex/pull/169) |
| 15 | [Musical sections](plugins/reel-studio/skills/edit/references/beats.md) | Set a cut rate for each verse or chorus, keep dialogue and end on the final accent. Review estimated section boundaries. | [#180](https://github.com/TrafimBrokh/reel-studio-codex/pull/180) |
| 16 | [Speed curve](plugins/reel-studio/skills/edit/references/speedcurve.md) · [Render](plugins/reel-studio/skills/edit/references/ramp.md) | Adjust speed from 0.25× to 20×, freeze a frame and revisit curve points. Keep the original media available. | [#137](https://github.com/TrafimBrokh/reel-studio-codex/pull/137) [#185](https://github.com/TrafimBrokh/reel-studio-codex/pull/185) |
| 17 | [Preview proxies](plugins/reel-studio/skills/edit/references/studio.md) | Edit large videos with automatic previews up to 720p. Switch back to full resolution or export from source files. | [#170](https://github.com/TrafimBrokh/reel-studio-codex/pull/170) |
| 18 | [Color and texture](plugins/reel-studio/skills/edit/references/grade.md) | Preview a .cube LUT, adjust grain, vignette and distortion, and keep the settings for another pass. | [#145](https://github.com/TrafimBrokh/reel-studio-codex/pull/145) [#161](https://github.com/TrafimBrokh/reel-studio-codex/pull/161) |
| 19 | [iPhone](plugins/reel-studio/skills/edit/references/ios.md) · [Android](plugins/reel-studio/skills/edit/references/android.md) · [Web](plugins/reel-studio/skills/edit/references/mobile.md) | Native source projects edit and export MP4. iPhone adds voice recording and on-device captions. The web app supports multiple drafts and optional processing on your Mac. | [#121](https://github.com/TrafimBrokh/reel-studio-codex/pull/121) [#124](https://github.com/TrafimBrokh/reel-studio-codex/pull/124) [#131](https://github.com/TrafimBrokh/reel-studio-codex/pull/131) [#134](https://github.com/TrafimBrokh/reel-studio-codex/pull/134) [#140](https://github.com/TrafimBrokh/reel-studio-codex/pull/140) [#153](https://github.com/TrafimBrokh/reel-studio-codex/pull/153) [#160](https://github.com/TrafimBrokh/reel-studio-codex/pull/160) [#166](https://github.com/TrafimBrokh/reel-studio-codex/pull/166) [#175](https://github.com/TrafimBrokh/reel-studio-codex/pull/175) [#176](https://github.com/TrafimBrokh/reel-studio-codex/pull/176) [#184](https://github.com/TrafimBrokh/reel-studio-codex/pull/184) [#189](https://github.com/TrafimBrokh/reel-studio-codex/pull/189) |
| 20 | [Handoff](plugins/reel-studio/skills/edit/references/mobile_handoff.md) · [Sync](plugins/reel-studio/skills/edit/references/project_sync.md) | Move compatible web edits with media in a .reelpack. Sync versions between Macs and resolve conflicts in your own mirrored folder. | [#155](https://github.com/TrafimBrokh/reel-studio-codex/pull/155) [#186](https://github.com/TrafimBrokh/reel-studio-codex/pull/186) [#195](https://github.com/TrafimBrokh/reel-studio-codex/pull/195) |
| 21 | [Niche feed](plugins/reel-studio/skills/edit/references/trends.md) · [PeerTube](plugins/reel-studio/skills/edit/references/peertube.md) | Start with offline prompts. Optionally add public sources or import your Reels data. Metrics stay tied to their sources. | [#181](https://github.com/TrafimBrokh/reel-studio-codex/pull/181) [#191](https://github.com/TrafimBrokh/reel-studio-codex/pull/191) |
| 22 | [Account ideas](plugins/reel-studio/skills/edit/references/account_ideas.md) · [YouTube](plugins/reel-studio/skills/edit/references/youtube_stats.md) | Get three ideas from leading posts in an export or an authorized Instagram account. Add watch time for your YouTube channel. | [#147](https://github.com/TrafimBrokh/reel-studio-codex/pull/147) [#183](https://github.com/TrafimBrokh/reel-studio-codex/pull/183) |
| 23 | [Content calendar](plugins/reel-studio/skills/edit/references/content_plan.md) | Plan a week from one topic. Add examples and peer comparisons from your data. Open the offline HTML or host the optional link viewer. | [#139](https://github.com/TrafimBrokh/reel-studio-codex/pull/139) [#172](https://github.com/TrafimBrokh/reel-studio-codex/pull/172) [#187](https://github.com/TrafimBrokh/reel-studio-codex/pull/187) |
| 24 | [Video API variants](plugins/reel-studio/skills/edit/references/video_api.md) | Request up to five references for approximate color matching and up to 20 versions with different cuts, looks or sizes. | [#130](https://github.com/TrafimBrokh/reel-studio-codex/pull/130) [#190](https://github.com/TrafimBrokh/reel-studio-codex/pull/190) |
| 25 | [Batch revisions](plugins/reel-studio/skills/edit/references/revise_project.md) · [Export](plugins/reel-studio/skills/edit/references/video_api.md) | Revise multiple IDs, add media and re-export at another size or format. Earlier versions remain available. | [#127](https://github.com/TrafimBrokh/reel-studio-codex/pull/127) [#136](https://github.com/TrafimBrokh/reel-studio-codex/pull/136) [#141](https://github.com/TrafimBrokh/reel-studio-codex/pull/141) [#192](https://github.com/TrafimBrokh/reel-studio-codex/pull/192) [#194](https://github.com/TrafimBrokh/reel-studio-codex/pull/194) |
| 26 | [Large uploads](plugins/reel-studio/skills/edit/references/multipart_upload.md) · [Import](plugins/reel-studio/skills/edit/references/stream_import.md) | Supply up to 200 inputs and three hours of video, with chunked uploads up to 10 GiB each. Import HTTPS files and Drive folders. Output runs up to 30 minutes. | [#123](https://github.com/TrafimBrokh/reel-studio-codex/pull/123) [#128](https://github.com/TrafimBrokh/reel-studio-codex/pull/128) [#138](https://github.com/TrafimBrokh/reel-studio-codex/pull/138) [#149](https://github.com/TrafimBrokh/reel-studio-codex/pull/149) [#159](https://github.com/TrafimBrokh/reel-studio-codex/pull/159) [#162](https://github.com/TrafimBrokh/reel-studio-codex/pull/162) |
| 27 | [Retries](plugins/reel-studio/skills/edit/references/api_ops.md) · [Webhooks](plugins/reel-studio/skills/edit/references/api_notifications.md) · [Budget](plugins/reel-studio/skills/edit/references/api_budget.md) | Reuse a request key for up to 24 hours within the session. Webhooks allow 12 attempts. The local spending cap defaults to zero. | [#120](https://github.com/TrafimBrokh/reel-studio-codex/pull/120) [#126](https://github.com/TrafimBrokh/reel-studio-codex/pull/126) [#133](https://github.com/TrafimBrokh/reel-studio-codex/pull/133) [#167](https://github.com/TrafimBrokh/reel-studio-codex/pull/167) [#171](https://github.com/TrafimBrokh/reel-studio-codex/pull/171) [#174](https://github.com/TrafimBrokh/reel-studio-codex/pull/174) |

### Setup and limits

- **Desktop.** Built-in commands interpret common English and Russian phrases. An optional local Ollama model handles open-ended requests. Check transcripts, speaker cuts, detected actions and style estimates against the source.
- **Phones.** The repository contains [Xcode](native/ios) and [Android Studio](native/android) projects to build and a separate [web app](mobile). Features vary. Automatic transcription is available on iPhone and through the optional web app server. Native drafts stay on the device.
- **Services.** Sync, remote Mac processing and shareable plan links use your own infrastructure. The feed uses offline ideas and selected sources. Supply Instagram or TikTok examples for peer comparisons. No paid generation provider is bundled.

## Reel Studio 4.0

Use **⌥T** to open the [tools menu](plugins/reel-studio/skills/edit/references/studio.md). Select a clip, open **Чат**, type “zoom in by 20%” and review the proposal. Choose **Применить** to apply and **⌘Z** to undo. For a short preview, set the boundaries with **I** and **O**, then choose **Инструменты → Проект → Экспорт с настройками**. The regular **Экспорт** button always exports the entire timeline.

> $reel-studio:edit Cut the interview to one minute. Keep complete answers, match B-roll from shots/ to the dialogue, highlight key words and keep captions clear of faces. Open the project for review.

Short chat commands and prompt edits use offline rules. For free-form requests or frame analysis, configure your own local Ollama model. Connected services require your own credentials and permissions. Check destinations and costs before transferring data.

### 28 features in version 4

Follow the guide links for examples. Some tools run through Codex or the command line. The last column links to the original pull requests.

| # | Guide | What it does | PR |
| --- | --- | --- | --- |
| 1 | [Scene descriptions](plugins/reel-studio/skills/edit/references/describe.md) | Imported videos are indexed in the background. English descriptions are estimates. | [#95](https://github.com/TrafimBrokh/reel-studio-codex/pull/95) [#106](https://github.com/TrafimBrokh/reel-studio-codex/pull/106) |
| 2 | [B-roll from speech](plugins/reel-studio/skills/edit/references/broll.md) | Match SRT cues with local footage using CLIP or keywords. Keep the original dialogue. | [#79](https://github.com/TrafimBrokh/reel-studio-codex/pull/79) |
| 3 | [Take selection](plugins/reel-studio/skills/edit/references/takes.md) | Compare speech, audio quality, motion, sharpness and head pose. Eye contact is approximate. | [#80](https://github.com/TrafimBrokh/reel-studio-codex/pull/80) |
| 4 | [Timed highlights](plugins/reel-studio/skills/edit/references/highlights.md) | Pick passages from a timed transcript to fit a target duration. Check quotes in context. | [#81](https://github.com/TrafimBrokh/reel-studio-codex/pull/81) |
| 5 | [Channel style](plugins/reel-studio/skills/edit/references/style_memory.md) | Learn from approved timelines and apply measured settings to another edit. | [#75](https://github.com/TrafimBrokh/reel-studio-codex/pull/75) |
| 6 | [Multiple references](plugins/reel-studio/skills/edit/references/stylematch.md) | Weight pacing, color, text and audio separately. The first reference sets duration. | [#82](https://github.com/TrafimBrokh/reel-studio-codex/pull/82) |
| 7 | [Automatic variations](plugins/reel-studio/skills/edit/references/variations.md) | Create up to 20 cuts with different timing, order and framing. Review dialogue edits. | [#85](https://github.com/TrafimBrokh/reel-studio-codex/pull/85) |
| 8 | [Marked screenshots](plugins/reel-studio/skills/edit/references/markup.md) | Use one mark per screenshot to blur a fixed region or add or move a title. | [#96](https://github.com/TrafimBrokh/reel-studio-codex/pull/96) |
| 9 | [Editor chat](plugins/reel-studio/skills/edit/references/tool_chat.md) | Preview a command in the context of a clip, range and playhead. Optional local vision can inspect a frame. | [#101](https://github.com/TrafimBrokh/reel-studio-codex/pull/101) [#102](https://github.com/TrafimBrokh/reel-studio-codex/pull/102) |
| 10 | [Ripple editing](plugins/reel-studio/skills/edit/references/ripple.md) | Insert a gap or remove time across unlocked tracks. | [#78](https://github.com/TrafimBrokh/reel-studio-codex/pull/78) |
| 11 | [Object masks](plugins/reel-studio/skills/edit/references/smart_mask.md) | Select a subject and follow its outline with Apple Vision. Check occlusions. | [#87](https://github.com/TrafimBrokh/reel-studio-codex/pull/87) |
| 12 | [Parameter keyframes](plugins/reel-studio/skills/edit/references/automation.md) | Animate volume, effect strength, saturation, contrast and brightness independently. | [#89](https://github.com/TrafimBrokh/reel-studio-codex/pull/89) |
| 13 | [Layouts](plugins/reel-studio/skills/edit/references/layouts.md) | Replace cells in ten layouts including split screen, grids and picture in picture. | [#83](https://github.com/TrafimBrokh/reel-studio-codex/pull/83) |
| 14 | [Vector layers](plugins/reel-studio/skills/edit/references/vectors.md) | Edit shapes, Bézier paths, strokes and fills. | [#90](https://github.com/TrafimBrokh/reel-studio-codex/pull/90) |
| 15 | [Range export](plugins/reel-studio/skills/edit/references/export-range.md) | Trim video and subtitles to a range. Project JSON keeps the full timeline. | [#76](https://github.com/TrafimBrokh/reel-studio-codex/pull/76) |
| 16 | [Encoding controls](plugins/reel-studio/skills/edit/references/export-settings.md) | Set bitrates, estimate file size and choose from six delivery presets. | [#93](https://github.com/TrafimBrokh/reel-studio-codex/pull/93) |
| 17 | [Motion presets](plugins/reel-studio/skills/edit/references/motion.md) | Save clip motion in the editor or package editable Remotion code and inputs via CLI. | [#88](https://github.com/TrafimBrokh/reel-studio-codex/pull/88) |
| 18 | [Caption placement](plugins/reel-studio/skills/edit/references/caption_position.md) | Move karaoke captions away from detected faces. | [#77](https://github.com/TrafimBrokh/reel-studio-codex/pull/77) |
| 19 | [Word emphasis](plugins/reel-studio/skills/edit/references/caption_emphasis.md) | Emphasize automatic or hand-picked keywords with animated size and color. | [#91](https://github.com/TrafimBrokh/reel-studio-codex/pull/91) |
| 20 | [Microphone](plugins/reel-studio/skills/edit/references/record.md) | Preview a take before placing it at the playhead. Browser permission is required. | [#86](https://github.com/TrafimBrokh/reel-studio-codex/pull/86) |
| 21 | [Audio processing](plugins/reel-studio/skills/edit/references/audiofx.md) | Compare EQ, filtering, compression, reverb and echo against the original. | [#94](https://github.com/TrafimBrokh/reel-studio-codex/pull/94) |
| 22 | [Freesound effects](plugins/reel-studio/skills/edit/references/freesound.md) | Search short CC0 sound effects with your API key. Verify each license before import. | [#97](https://github.com/TrafimBrokh/reel-studio-codex/pull/97) |
| 23 | [Shared media](plugins/reel-studio/skills/edit/references/media_library.md) | Deduplicate and relink media across projects in your folder. Dropbox sync is optional. | [#98](https://github.com/TrafimBrokh/reel-studio-codex/pull/98) |
| 24 | [Mobile web app](plugins/reel-studio/skills/edit/references/mobile.md) | Capture, trim, add titles and audio, then export locally in real time. Codec support varies. | [#103](https://github.com/TrafimBrokh/reel-studio-codex/pull/103) |
| 25 | [Personalized ideas](plugins/reel-studio/skills/edit/references/trends.md) | Import authorized Reels statistics and rank ideas using feedback. The database starts empty. | [#100](https://github.com/TrafimBrokh/reel-studio-codex/pull/100) |
| 26 | [Weekly plan](plugins/reel-studio/skills/edit/references/content_plan.md) | Turn product-page copy into seven draft scripts and an ICS calendar. Verify product claims. | [#99](https://github.com/TrafimBrokh/reel-studio-codex/pull/99) |
| 27 | [Notion](plugins/reel-studio/skills/edit/references/notion.md) / [Instagram Direct](plugins/reel-studio/skills/edit/references/ig_direct.md) | Read briefs, save approved plans or reply to a recent inbound message with permission. | [#92](https://github.com/TrafimBrokh/reel-studio-codex/pull/92) [#84](https://github.com/TrafimBrokh/reel-studio-codex/pull/84) |
| 28 | [Brief](plugins/reel-studio/skills/edit/references/director.md) / [Video API](plugins/reel-studio/skills/edit/references/video_api.md) | Upload raw media to a local service, request an edit, revise it and download video and JSON. | [#104](https://github.com/TrafimBrokh/reel-studio-codex/pull/104) [#105](https://github.com/TrafimBrokh/reel-studio-codex/pull/105) |

## More editing workflows

Use the browser for timeline edits. For automated work, describe the result in Codex or follow the linked command-line guides. Reel Studio 5 reads and writes version 2 project JSON.

> $reel-studio:edit Use reference.mp4 to set the pacing of my clips in shots/. Try two different opening shots. Keep both projects and open the first one for review.

| Goal | Tools |
| --- | --- |
| Make a first cut | Match [reference pacing, color, text placement and dynamics](plugins/reel-studio/skills/edit/references/stylematch.md), [cut on beats](plugins/reel-studio/skills/edit/references/beats.md), [rank retakes](plugins/reel-studio/skills/edit/references/takes.md), [align camera transcripts](plugins/reel-studio/skills/edit/references/multicam.md) and [compare alternate edits](plugins/reel-studio/skills/edit/references/variations.md). Check repeats, lip sync and camera drift. |
| Find and follow subjects | Use [local CLIP search](plugins/reel-studio/skills/edit/references/semantic.md) on sampled frames, [portrait reframing](plugins/reel-studio/skills/edit/references/reframe.md) and [object tracking](plugins/reel-studio/skills/edit/references/track.md). After CLIP setup, try `lighthouse at night` in **Сцены** and press Enter. |
| Reuse a look | Fill [interview, product and travel templates](plugins/reel-studio/skills/edit/references/templates.md), save custom layouts and apply [colors and a logo](plugins/reel-studio/skills/edit/references/brandkit.md). |
| Shape motion | Use [continuous speed ramps](plugins/reel-studio/skills/edit/references/ramp.md) and [zoom in, zoom out, swipe, light leak and film burn](plugins/reel-studio/skills/edit/references/transitions.md). |
| Composite and grade | Animate [custom masks](plugins/reel-studio/skills/edit/references/paths.md), [feather or invert edges](plugins/reel-studio/skills/edit/references/alpha.md), [grade with curves and LUTs](plugins/reel-studio/skills/edit/references/grade.md) and [apply adjustments to lower tracks](plugins/reel-studio/skills/edit/references/adjust.md). Regenerate rendered layers when the underlying media or timing changes. |
| Add captions and graphics | [Highlight words](plugins/reel-studio/skills/edit/references/karaoke.md), [group cues by voice](plugins/reel-studio/skills/edit/references/speakers.md), [save caption styles](plugins/reel-studio/skills/edit/references/caption_presets.md) and [animate lists and callouts in React and Remotion](plugins/reel-studio/skills/edit/references/motion.md). Specify speaker count and review ambiguous segments. |
| Mix sound | [Reduce dialogue noise](plugins/reel-studio/skills/edit/references/voice_clean.md), [narrate a script](plugins/reel-studio/skills/edit/references/voiceover.md), [choose from eight built-in effects](plugins/reel-studio/skills/edit/references/sfx.md) and [align cues to markers](plugins/reel-studio/skills/edit/references/sound_cue.md). |
| Revise the timeline | Open **Микшер** to group, mute, solo and adjust tracks. Press **M** for markers, open **Звуки** for effects and use [version history](plugins/reel-studio/skills/edit/references/versions.md) to review earlier cuts. Snapshots reference original media. |

### Optional setup

Install only the components you need. The first run downloads dependencies. CLIP needs the speech environment or the packages in its guide. Remotion requires Node.js and npm.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
python3 -B "$S/semantic.py" setup
python3 -B "$S/voice_clean.py" --setup
python3 -B "$S/motion.py" setup
```

With access to the relevant Codex tools, generate [artwork through ImageGen](plugins/reel-studio/skills/edit/references/artwork.md) or [an original soundtrack](plugins/reel-studio/skills/edit/references/score.md), speech and effects through Sound. The scripts prepare a brief and place the returned assets in the edit. [Pexels video search](plugins/reel-studio/skills/edit/references/stock.md) requires an API key and imports silent footage.

### Other devices and services

- The [mobile web app](plugins/reel-studio/skills/edit/references/mobile.md) saves drafts and exports 720p or 1080p video using MP4 or WebM depending on the browser. Serve the contents of `mobile/` over HTTPS to install it on a phone. To continue editing on a Mac, transfer the JSON and matching media.
- A [detached job](plugins/reel-studio/skills/edit/references/cloud.md) can continue on your always-on Mac or rented Mac after the client disconnects. Wait for worker confirmation before closing the laptop.
- The [render API](plugins/reel-studio/skills/edit/references/render_api.md) runs on loopback with a bearer token. Use the [OpenAPI contract](plugins/reel-studio/skills/edit/references/render.openapi.json) and opt into [signed webhooks](plugins/reel-studio/skills/edit/references/hooks.md). Operators configure their own gateway for remote clients.
- Transfer approved files with [Google Drive](plugins/reel-studio/skills/edit/references/gdrive.md) or [Dropbox](plugins/reel-studio/skills/edit/references/dropbox_media.md). Deliver exports to [YouTube](plugins/reel-studio/skills/edit/references/youtube_publish.md), [Instagram](plugins/reel-studio/skills/edit/references/instagram.md) or the [TikTok draft inbox](plugins/reel-studio/skills/edit/references/tiktok.md). [TikTok Direct Post](plugins/reel-studio/skills/edit/references/tiktok_publish.md) includes creator review.
- Read [YouTube](plugins/reel-studio/skills/edit/references/youtube_stats.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_insights.md) and [TikTok](plugins/reel-studio/skills/edit/references/tiktok_stats.md) statistics. Review comments on [YouTube](plugins/reel-studio/skills/edit/references/youtube_comments.md), [Instagram](plugins/reel-studio/skills/edit/references/ig_comments.md) and [TikTok Business](plugins/reel-studio/skills/edit/references/tiktok_comments.md).

Connected workflows require your own credentials and platform permissions. Some actions need a professional account or approved app. Review the offline preview before explicitly requesting any transfer, publication or reply.

## Basic editing

| Task | How it works |
| --- | --- |
| [Find a shot](plugins/reel-studio/skills/edit/references/scenes.md) | Search sampled frames by visual labels, Russian or English screen text, speech or visual similarity. |
| [Edit speech](plugins/reel-studio/skills/edit/references/edit.md) | Cut pauses, revise the cut list, retime subtitles and extract a cover. |
| [Build a timeline](plugins/reel-studio/skills/edit/references/timeline.md) | Stack video, images, text and audio on up to 32 tracks. Animate position, scale, rotation and opacity. Use masks, fades, speed changes and dialogue ducking. |
| [Remove a background](plugins/reel-studio/skills/edit/references/matte.md) | Extract people or foreground subjects with Apple Vision and save a transparent ProRes 4444 layer or a solid-background MP4. |
| [Export a batch](plugins/reel-studio/skills/edit/references/jobs.md) | Render locally in the background or explicitly use your own second Mac over SSH. For this connected mode keep both machines online. For disconnected operation see the detached job above. |

Additional guides cover [animated titles](plugins/reel-studio/skills/edit/references/animation.md), [planning and sourcing footage](plugins/reel-studio/skills/edit/references/production.md) and [comparing post performance](plugins/reel-studio/skills/edit/references/research.md).

## Render without the browser

After building the demo, run these commands from the checkout with the Python environment active. Pick a fresh output directory for each export.

```sh
S="$PWD/plugins/reel-studio/skills/edit/scripts"
D="work/wild-north"
python3 -B "$S/timeline.py" check "$D/project.json"
python3 -B "$S/timeline.py" render "$D/project.json" --out "$D/take-01"
python3 -B "$S/reel.py" review "$D/take-01/export.mp4" --plan "$D/take-01/project.json" -o "$D/take-01/check"
```

Use `--format webm` for VP9, `--duck` to lower a separate audio bed under video sound or `--size 2160x3840` for a larger canvas. Output is SDR at 24, 25, 30, 50 or 60 fps. The default is 30. Deselect clips to change the project rate. A project JSON references media files. Keep those files and imported assets with your project.

## Privacy and development

The editor listens on loopback. Keep the session URL private. Scene indexes can contain thumbnails, transcripts and absolute paths. Keep personal footage, indexes, working projects and credentials out of Git. The local tools need no video service subscription. Codex, model downloads, optional online research and a user-configured SSH worker have their own network requirements. No hosted render service is included.

Run `python3 -B -m unittest discover -s tests -v` from the repository root. Tests create temporary media. Please use a separate branch and pull request for each feature. Include a small reproducible test and describe any new dependencies.

## Credits and license

Maintained by [TrafimBrokh](https://github.com/TrafimBrokh). This independent adaptation builds on the MIT-licensed scripts and skills in [Aiden Johnston’s Reel Studio](https://github.com/AidenJohnston/reel-studio/tree/c07939d43c32ed7559f3d85c7dd399b8f02b2ed7). It excludes the restricted course materials. The [MIT license](LICENSE) covers this project. External programs and model weights keep their respective licenses.
