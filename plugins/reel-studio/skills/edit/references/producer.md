# Producer workflow

Use this for end-to-end short films and talking-head edits. Start in the working project, with `S` set to the absolute path of the edit skill’s `scripts` folder. Choose a new output directory for each command. A trusted local v2 project and its original files must remain available. No account is needed to cut and export.

## Before the edit

Read `brand.md` if present. A [brief template](../assets/brand.example.md) covers the audience, promise, visual treatment, restrictions and closing action. Check the facts with the supplied material. Write a short `script.md` with spoken lines, times, shots and on-screen words. Mark missing evidence. These documents guide the Codex producer. The Python cutter only interprets the supported [edit brief](auto_edit.md), never arbitrary prose in the brand file.

## Make the first cut

```sh
python3 -B "$S/producer.py" draft take.mp4 --language en \
  --brief '30 seconds, 9:16, title "A day at sea"' --broll detail.mp4 \
  --out work/story
```

If the creator selected a channel, consult [its approved rules](director_memory.md). For new cuts from recordings, pass `--channel "Kitchen lessons"` to apply the selected channel’s framing, fade and zoom defaults. An explicit edit instruction takes precedence. Pass `--memory-library PATH` for a custom rule folder. Leave both flags out for a prebuilt project.

The speech workflow transcribes locally or accepts `--srt`. Use `--no-speech` for a visual montage. Pass optional `--topic`, `--exclude`, `--end-with`, `--basic` or `--size` as in auto edit. Use `--project previous/project.json` instead of recordings to start from a hand edit. In that case the brief is a note, with no automatic recut.

- Watch `cut/export.mp4` with the creator. Read `cut.md` for retained source spans, narration when available and the cut ID. Check names, numbers, the words on either side of every cut, pauses worth keeping and the promise of the opening.
- The preview contains one primary picture lane with its source audio and voice-role clips. The lowest picture lane is selected unless `--track N` specifies another zero-based lane. Use `--keep-audio` to include other audio tracks. Text, visual cutaways and other picture lanes are withheld from the preview. In-camera and baked-in effects remain visible. Review complex multicam edits in Studio.
- `assembly/project.json` retains the complete proposed timeline. For media-based cuts, read `assembly/review.json` and `assembly/brief.json` for unmet requests. Edit the assembly in Studio. If the story needs a different order or timing, save the changes and run `draft --project` again to show a new preview.

## Finish that cut

After accepting the story, use [HyperFrames](hyperframes.md) for a visual explanation if needed. The example assumes an edit long enough to contain this card. Change the wording, placement and colors for the project.

```sh
python3 -B "$S/hyperframes.py" create --brand 'AT SEA' --value 'Dawn' \
  --label 'The first crossing' --duration 2 --at 4 \
  --project work/story/assembly/project.json --out work/insert
python3 -B "$S/producer.py" finish work/story --approved-cut "$CUT_ID" \
  --project work/insert/project.json --out work/v1
```

Set `CUT_ID` to the `cut` value from the reviewed draft. Omit the insert command and `--project` to render the existing assembly. The ID is a version check, not an authorization mechanism. It binds the preview, the selected story lane, its source file contents and the narration mix. The tool rejects a stale cut. It allows changes to other layers such as cutaways, titles, new audio beds and effects, so always review the final export in full. A user may delegate editorial approval up front. Never infer approval to upload media or spend money from that delegation.

The final folder keeps an editable `project.json`, `export/export.mp4`, `export/build.md` and available subtitles. Keep the assembly, insert media and originals in place. Publication is a separate action.

## Review and revise

Every `finish` run also checks the actual MP4 locally. Open `review.md` for the action list and `review/review.html` for evidence. Inspect `review/frames/contact-sheet.jpg`, zoom in on individual images and play the audio at the marked moments. Review the entire short when possible. A missing frame guide or an optional module failure produces a warning. A successful export remains `needs_review` until the editor has checked it.

The [opening worksheet](opening_review.md) includes up to 32 stills at quarter-second intervals. Compare the first picture, arrival of sound and first proof of the promise. The worksheet continues at one frame per second after the opening, increasing the spacing for films over 188 seconds. Follow `review/opening/review.md` to see every page. Use `--no-opening` to skip this pass and keep the compact frame map.

Use `--no-faces` to skip Apple Vision. Use `--fix` for a separate, deterministic [repair copy](visual_repair.md) and repeat `--lock-track N` to protect additional tracks. The report describes the original render. A separate [Gemini review](gemini_review.md) of this version requires explicit consent for sending the final movie with sound and potential API charges. Only then add `--gemini-upload` to this one finish command, or run the standalone review on an existing MP4. Never do both for one review. With separate permission for dialogue, include `--script work/script/spoken.txt --allow-script` on the same invocation. These flags compare the reviewed text with the rendered film. Never send a complete production brief. `delivery.json` records the counts of opening samples and lines compared.

After checking the notes, make the smallest justified edit in a copy. Mark declined suggestions and reasons. Use a fresh directory, for example `--out work/v2 --compare work/v1`. The comparison uses `delivery.json` for counts of local technical errors and warnings on the same approved story. It does not measure audience retention or prove the edit improved. If dialogue or the base picture changes, draft again and obtain a new version decision.
