# Producer workflow

Use this for end-to-end short films and talking-head edits. Start in the working project, with `S` set to the absolute path of the edit skill’s `scripts` folder. Choose a new output directory for each command. A trusted local v2 project and its original files must remain available. No account is needed to cut and export.

## Before the edit

Read `brand.md` if present. A [brief template](../assets/brand.example.md) covers the audience, promise, visual treatment, restrictions and closing action. Check the facts with the supplied material. Write a short `script.md` with spoken lines, times, shots and on-screen words. Mark missing evidence. These documents guide the Codex producer. The Python cutter only interprets the supported [edit brief](auto_edit.md), never arbitrary prose in the brand file.

## Start a recurring episode

Use this optional path for a creator who wants a reusable local channel library. For one film, continue straight to the first cut. For a new [workspace](channel_workspace.md), choose an unused directory. Omit `--agents` unless the creator wants project roles. Complete `brand.md` before `start`. Skip `init` for an existing channel.

```sh
python3 -B "$S/production.py" init --home North --channel North --agents
python3 -B "$S/production.py" start --home North --episode first-crossing --topic "Lake crossing at dawn" --platform instagram --query paddle
```

Open the returned episode folder. Review `context.md` and `context.json` before assigning work. The topic selects [prior notes](creator_library.md), [channel results](creator_results.md) and five writing prompts. The optional query narrows footage and studies. A matching phrase can be useful even when there are no measured results. Check which entries actually exceed a comparable median and verify permissions before reusing a shot. Keep study material off the timeline.

If the channel has an approved [music index](music-library.md) at `marketing/assets/music/index/music-library.json`, add `--mood calm --energy 0.3` to `production.py start` for a shortlist. Repeat `--mood` as needed and choose energy from 0 to 1. Check `musicRequest` and `tracks` in `context.json`, then listen to the intended section. To estimate missing labels when building a new index, use `music_library.py index` with `--analyze` and inspect the confidence and warnings.

The producer owns the cut. In parallel, the researcher can compare posts and write `research/brief.md` while the librarian checks asset IDs, rights and source times for `shots.md`. Resolve disagreements against the original evidence. Use the [screenplay guide](screenplay.md) for a new script, then let an independent reviewer inspect the export. If running without agents, use these same handoffs in sequence.

For an episode assembled from catalogue footage, use the `reel-studio:library` workflow. If the creator wants new files indexed, run `production.py ingest --home North --confirm-silent` **before** `start` on a selected `North/marketing/drop` containing only owned clips without audio streams. Use `--confirm-original-audio` instead for owned speech or ambience without music. The catalogue copies are silent. Check IDs, missing candidates and rejected files.

After playback, set `CLIP_ID` to a permitted video ID and use the original spoken recording for the main picture. Repeat `--use-clip` for additional cutaways. Use the direct commands in the next section for a standalone cut. Continue with the draft path returned by the route you chose.

```sh
python3 -B "$S/production.py" draft --home North --episode first-crossing --media take.mp4 --use-clip "$CLIP_ID" --words take.words.json --talking-head --short-captions
```

## Make the first cut

```sh
python3 -B "$S/producer.py" draft take.mp4 --language en \
  --brief '30 seconds, 9:16, title "A day at sea"' --broll detail.mp4 \
  --out work/story
```

If the creator selected a channel, consult [its approved rules](director_memory.md). For new cuts from recordings, pass `--channel North --memory-library North/marketing/feedback` from the directory above the example workspace to apply the selected channel’s framing, fade and zoom defaults. An explicit edit instruction takes precedence. Substitute the selected channel and rule folder. Leave both flags out for a prebuilt project.

The speech workflow transcribes locally or accepts `--srt`. Use `--no-speech` for a visual montage. Pass optional `--topic`, `--exclude`, `--end-with`, `--basic` or `--size` as in auto edit. Use `--project previous/project.json` instead of recordings to start from a hand edit. In that case the brief is a note, with no automatic recut.

For presenter footage with real word timings, try this alternative in a fresh directory. The clean preview lets you judge speech before the graphics. The title belongs to the layered version.

```sh
python3 -B "$S/producer.py" draft take.mp4 --language en --brief '30 seconds, 9:16' \
  --talking-head --words take.words.json --short-captions --hook "Before sunrise" \
  --broll detail.mp4 --out work/presenter
```

Follow the [word timing rules](auto_edit.md). Match each source recording to its word file. Check the tightened pauses and listen to both sides of any removed hesitation. For [short captions](short-captions.md), inspect the title above the face, isolated words, names, graphic boundaries and last line. Pass edited `assembly/words.json` to later caption or mix steps without remapping it to the source again. Keep the provided `captions.srt` for the spoken text.

For drafts from recordings, use these options individually or together. Check the evidence in `assembly/review.json`.

- For repeated readings within one recording, [`--delivery calm`](take-voice.md) favours a steadier performance. Check `delivery.decisions` and listen to the alternatives before keeping a changed choice. To compare separate recordings of the same line, use `takes.py` with `--alternate`.
- For a word-timed presenter, add [`--adaptive-opening`](adaptive-opening.md) to `--talking-head`. Inspect `broll.opening` for the chosen pace and reasons. Watch the layered edit to judge inserts that the clean preview omits.

### Check the story

- Watch `cut/export.mp4` with the creator or review it yourself under delegated editorial approval. Read `cut.md` for retained source spans, narration when available and the cut ID. Check names, numbers, the words on either side of every cut, pauses worth keeping and the promise of the opening.
- The preview contains one primary picture lane with its source audio and voice-role clips. The lowest picture lane is selected unless `--track N` specifies another zero-based lane. Use `--keep-audio` to include other audio tracks. Text, visual cutaways and other picture lanes are withheld from the preview. In-camera and baked-in effects remain visible. Review complex multicam edits in Studio.
- Start further edits from the returned `assembly` path. Normally this is `assembly/project.json`. With short captions use `captions/project.json` and retain the underlying assembly. For media-based cuts, read `assembly/review.json` and `assembly/brief.json` for unmet requests. Edit the assembly in Studio. If the story needs a different order or timing, save the changes and run `draft --project` again to show a new preview.

## Finish that cut

Once the story is accepted, use [`line_motion.py`](line-motion.md) to illustrate an exact spoken phrase. Supply the edited `assembly/words.json`, the line and the assembly project returned by the draft. Check `line.json` against the dialogue and watch the insert for timing and caption overlap. Pass the resulting `project.json` to `finish --project`.

For a standalone visual explanation, use [HyperFrames](hyperframes.md). The example assumes an edit long enough to contain this card. Change the wording, placement and colors for the project.

```sh
python3 -B "$S/hyperframes.py" create --brand 'AT SEA' --value 'Dawn' \
  --label 'The first crossing' --duration 2 --at 4 \
  --project work/story/assembly/project.json --out work/insert
python3 -B "$S/producer.py" finish work/story --approved-cut "$CUT_ID" \
  --project work/insert/project.json --out work/v1
```

Set `CUT_ID` to the `cut` value from the reviewed draft. Omit the insert command and `--project` to render the existing assembly. The ID checks the version. It binds the preview, the selected story lane, its source file contents and the narration mix. The tool rejects a stale cut. It allows changes to other layers such as cutaways, titles, new audio beds and effects, so always review the final export in full. A user may delegate editorial approval up front. Never infer approval to upload media or spend money from that delegation.

For an authorised [local recording](music-library.md), use a separate [mix](story-mix.md) to dip the bed during dialogue and place the lift at the visible reveal. Check the preview by ear. Pass the final derived timeline to `finish --project`. If the bed changes a reviewed audio mix, preview the changed story first.

If ready, include `--cover selected` with the [chosen cover](covers.md) directory or `--kit posts` with the complete [draft kit](publish_kit.md). Verify the copies in the delivery against this exact export. Keep the editable `project.json`, `export/export.mp4`, [full timeline notes](build-book.md) in `build.md`, the renderer's `export/build.md` and available subtitles. Keep the assembly, insert media and originals in place. Publication is a separate action.

## Review and revise

Every `finish` run also checks the actual MP4 locally. Open `review.md` for the action list and `review/review.html` for evidence. Inspect `review/frames/contact-sheet.jpg`, zoom in on individual images and play the audio at the marked moments. Review the entire short when possible. A missing frame guide or an optional module failure produces a warning. A successful export remains `needs_review` until the editor has checked it.

The [opening worksheet](opening_review.md) includes up to 32 stills at quarter-second intervals. Compare the first picture, arrival of sound and first proof of the promise. The worksheet continues at one frame per second after the opening, increasing the spacing for films over 188 seconds. Follow `review/opening/review.md` to see every page. Use `--no-opening` to skip this pass and keep the compact frame map.

For a presenter, add `--talking-check rapid` or `--talking-check intimate` to `finish` for a [local opening check](talking-check.md). Review ambiguous samples in playback. Read `verdict.md` and `verdict.json` alongside the evidence. Follow the [review loop](review_loop.md) to complete missing manual checks and carry unresolved fixes into the next pass. Give the editor one priority, the timestamp and the exact action.

Use `--no-faces` to skip Apple Vision. Use `--fix` for a separate, deterministic [repair copy](visual_repair.md) and repeat `--lock-track N` to protect additional tracks. The report describes the original render.

For format-specific checks, add `--review-format tutorial` or another [supported format](gemini_review.md) to `finish`. Read `reviewProfile` in `delivery.json`. This works locally. A Gemini review of this version requires explicit consent for sending the final movie with sound to Google and potential API charges. Only then add `--gemini-upload` to this one finish command, or run the standalone review on an existing MP4. Never do both for one review. With separate permission for dialogue, include `--script work/script/spoken.txt --allow-script` on the same invocation. These flags compare the reviewed text with the rendered film. Never send a complete production brief. `delivery.json` records the counts of opening samples and lines compared.

For one [verified recut](verified-recut.md), preview the proposed changes with `recut_plan.py preview`. After approval of that exact plan, run `verify_recut.py` with the matching project, verdict, plan and `--approved-plan` ID. This ID is distinct from the story cut ID. The command applies the plan to a copy and reviews the new render locally. Check `verification.md` and play the affected passages. The overall status remains `needs_review`.

After checking the notes, make the smallest justified edit in a copy. Mark declined suggestions and reasons. Use a fresh directory, for example `--out work/v2 --compare work/v1`. The comparison uses `delivery.json` for counts of local technical errors and warnings on the same approved story. Confirm each claimed improvement in playback. Report retention only from matching audience data. If dialogue or the base picture changes, draft again and obtain a new version decision.

## Reuse a finding

When the creator asks to retain a finding, write a concise episode `lesson.md` with the source, conditions, observation and next test. In the example channel above, run from the original project directory.

```sh
python3 -B "$S/production.py" archive --home North --episode first-crossing --include lesson
```

Select only kinds whose full contents the creator wants kept. Inspect files first. For example, `research` uses `research/brief.md`, `review` uses `delivery/verdict.md`, and `script` retains the selected spoken text from `script/script.json` plus a separate hook. For a shorter record, use the lesson alone. Check the returned IDs against the [notebook](creator_library.md) in the chosen workspace. Use [editor memory](director_memory.md) separately for an approved standing rule.
