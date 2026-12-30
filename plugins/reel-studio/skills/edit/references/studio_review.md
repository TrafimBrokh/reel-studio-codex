# Review the current edit

Open a project in [Studio](studio.md). Choose **Инструменты → Проект → Проверка ролика**. After a normal export you can also click **Проверить** next to **Скачать**. A local review can reuse a matching full MP4 from this session. Otherwise the editor renders a new full-resolution copy with the default settings. A custom export or a selected range does not stand in for the whole edit.

1. Choose whether to produce a corrected copy, check faces with Apple Vision and include a local model. Optionally select the matching retention CSV up to 2 MiB. To enable the model control, set `REEL_REVIEW_MODEL` to an installed [local vision model](film_vision.md) before launching Studio. Frames go to Ollama only if you check that option.
2. Click **Проверить ролик**. You can close the dialog and reopen it while the server works. Keep your media in place. The original, reports and any approved repair outputs are under `exports/`. When Studio reuses an export, it stays in its original folder. Review files can contain private frame evidence and audience measurements.
3. On **Проверка**, click a finding to seek the player. When a safe correction is available, switch between **Оригинал** and **После правок**. Check the revised video and any remaining warnings. **Применить к монтажу** stages the verified numeric changes as one undoable edit. Save separately. If the timeline changed, review the new version before applying changes.
4. **Режиссёр** shows estimated attention, energy, tone, pacing and composition. Scrub the graph to examine individual moments. **Удержание** uses only imported measurements. Both tabs and the optional model describe the original cut. Rerun after changes and only use analytics from the matching video.

**Новая проверка** starts a fresh pass with new options. Previous files stay on disk. Download the standalone [HTML or JSON report](film_review.md) for later review. Conservative [repairs](visual_repair.md) can adjust simple titles or extend a shot into a tiny gap. A previously trimmed frame may become visible. Lock tracks you want to protect. Creative decisions and uncertain findings remain yours.

## First eight seconds

The local opening pass starts enabled. Open **Первые секунды** in the results, check the stills against the sound and click the questions to seek the original. Download the image to inspect small text. A frame sample cannot detect every flash or measure audience retention. See [opening review](opening_review.md).

## Local frame map

The editor defaults to a [contact sheet and viewing checklist](producer_frames.md). Expand **Карта кадров** in **Проверка** to compare the opening, middle and last frame, download the sheet or jump to listening prompts in the original video. A sheet samples stills. Watch the moving image and listen to the actual audio. For working links to the individual frames, open `review.md` in `exports/review-…/analysis/frames/` alongside its images. The HTML report embeds the sheet.

## Optional full-video review with Google Gemini

1. Run [the Keychain setup](gemini_review.md) on your Mac or provide `GEMINI_API_KEY` through the local server environment before launching Studio. Keep the key out of the project, chat and browser. The option remains off by default, even with a configured key.
2. Select **Разобрать весь ролик в Google Gemini**. To compare dialogue with the picture, separately enable **Также отправить в Google текст реплик** and select a reviewed `spoken.txt` file with up to 40 lines. The editor sends those lines alongside the film only if enabled and confirmed. Select **Продолжить с Gemini…**. Check the project and duration in the confirmation. Approving sends a fresh full MP4 of the current timeline to Google, including all visible text and the entire mixed audio track if present. API charges may apply. The selected CSV, project JSON and repaired video stay local.
3. Each confirmation applies to one edit and the exact selected lines, and expires after two minutes if unused. Cancel to return to the local options. Once started, closing the dialog does not stop the job. See [Gemini review](gemini_review.md) for upload limits and the attempt to delete the remote file. Check any deletion warnings.
4. Open **Gemini** in the results. Unlocated lines have no seek button. Compare the transcript, visual evidence, graphic timing and information density for each line. Click a recommendation to seek the original cut. Verify the observation before making manual changes. Only the local deterministic repair engine can propose changes for **Применить к монтажу**. A failed model call triggers a local frame map when possible. Reviewing a later version requires fresh consent.
