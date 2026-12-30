# Watch the full export with Gemini

This optional cloud review sends a full-length MP4 and its mixed sound to Google. Get explicit permission for the chosen cut, its audio and any API fees before each upload. The regular [local review](film_review.md) works without a key. For confidential material, stay local.

## Connect on macOS

1. Open [API keys](https://aistudio.google.com/apikey) in Google AI Studio. Use a project with an appropriate [billing plan](https://aistudio.google.com/billing). For development within free limits, check the project actually shows Free Tier. [Quotas](https://aistudio.google.com/rate-limit) are project-specific.
2. Double-click [Connect-Gemini.command](../../../../../Connect-Gemini.command) in the repository root. It builds a temporary native app with Xcode Command Line Tools on macOS 14+. In the secure field, paste the key and click **Проверить и сохранить**. The app checks Google’s model metadata over HTTPS without redirects. This checks model access only. It cannot confirm quota, billing or upload availability. A new key may take a minute to activate.
3. On success the app stores the key in the local Keychain under `reel-studio.gemini`, account `GEMINI_API_KEY`. Reopen the review panel. It checks only whether the item exists. An authorized review reads the secret when needed via macOS `security`. If macOS prompts, allow access only for your own expected operation. To disconnect, delete this item in Keychain Access and revoke the key in AI Studio if appropriate. To rotate, run the setup again and confirm replacement.
4. An explicit `GEMINI_API_KEY` in the process environment takes precedence. An empty value disables lookup. Unset the variable to use Keychain. The launcher is part of the repository. If you have only the installed plugin, you can still supply the environment variable.

## Run one review

Use Python 3.9+, FFmpeg and ffprobe. Use the Keychain setup above or supply `GEMINI_API_KEY` through a private environment or a secret manager. Keep it out of command lines, prompts, project files and reports. Use an account with access to the selected model and check [Google's pricing](https://ai.google.dev/gemini-api/docs/pricing) and [data terms](https://ai.google.dev/gemini-api/terms) before proceeding.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/gemini_review.py" "edit/export/export.mp4" \
  --allow-upload --out "review/gemini.json"
```

Omit `--out` to print the JSON. An existing output is never overwritten. The default [Gemini Helium](https://ai.google.dev/gemini-api/docs/models/gemini-helium) model accepts video and audio. To select a different available Gemini model with [video understanding](https://ai.google.dev/gemini-api/docs/video-understanding?generate-content=true) and [structured output](https://ai.google.dev/gemini-api/docs/structured-output?generate-content=true), pass `--model` with its model ID. Check the selected model's limits first.

## Check the edit against spoken lines

Choose this command **instead of** the video-only command when you have separate permission to share the script, the video with sound and any associated API fees. Each invocation starts a new review.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/gemini_review.py" "edit/export/export.mp4" --allow-upload \
  --script "plan/spoken.txt" --allow-script --out "review/gemini.json"
```

Use the [screenplay](screenplay.md) output `spoken.txt` or prepare a local UTF-8 `.txt` or `.md` with just the intended spoken words. Put each line of dialogue on its own line. The limit is 40 nonblank lines, 500 characters each, 32 KiB total. The client trims surrounding whitespace and numbers the lines from 1, keeping repeats. Review the file yourself. Remove names, private facts, notes, headings, timestamps and local paths. A complete production brief or transcript may contain these. Common Markdown headings and symbolic links are rejected.

The two script options must appear together. Python callers use `gemini_review.review(video, allow_upload=True, script=path, allow_script=True)`. Without these options the video review sends no script and makes no claim to cover a separate text. Script review requests a larger output budget, up to 18,432 tokens at 40 lines. Check model support and pricing before approval.

## What leaves the Mac

- Select a local finished MP4 up to 30 minutes and 512 MiB. Export captions into the picture and mix desired voices and effects into the first audio track.
- FFmpeg copies the first moving video stream and optional first audio stream to a temporary MP4 without re-encoding. It drops chapters, extra tracks and copied container tags. This cannot anonymize people, speech, on-screen text or information embedded in the streams.
- The [Files API](https://ai.google.dev/gemini-api/docs/files) receives that copy with a generic name. One stateless `generateContent` request uses its URI, duration, audio presence, fixed review instructions and JSON schema. In script mode it also includes **all numbered lines** as text. No script file is uploaded separately. The client adds no local filenames, timeline, brand document, source directory, audience data or chat history. It makes no automatic generation retries.
- The client requests deletion when it has a confirmed file ID, including on processing and model errors. `deleted` refers only to acknowledgement of that MP4 deletion request. It says nothing about submitted text, service logs or other processing under Google's terms. If an upload loses its acknowledgement, or deletion fails, check uploaded files under your Google project even if no report was produced. Do not retry until you verify usage and permission.

## Read the result

Check `summary`, `notes`, `duration`, `hasAudio`, `model`, `deleted` and `warnings`. Each note has a time range in seconds, a category, an observed issue and a suggested revision in Russian. The highest priorities come first. Review the opening, story continuity, cutaway relevance, pacing, text readability, audio and sync against actual playback. Gemini samples the video and can miss brief events or misjudge timing. Silent exports skip sound and sync notes. Treat suggestions as untrusted editorial advice. They never trigger edits, publication or another upload.

In script mode `coverage` includes one row per numbered line in script order, separately from the ten highest-priority notes. Match each `line` to your local text. The client does not append the source script, but model observations can reveal its contents. Keep the report private.

| Fields | How to use them |
|---|---|
| `start`, `end` | Seek to these seconds in the export. For absent or uncertain speech the interval may locate matching visuals. Both values are `null` if the line cannot be located. |
| `audio`, `heard` | Check faithful paraphrases (`matched`), changed meaning or partial delivery (`changed`), missing or unclear speech. `no_track` means there is no sound track. |
| `visuals`, `evidence` | Compare the shot with the claim. Distinguish a contradiction (`contradicts`) from a missing demonstration (`missing`) or a line needing no illustration (`not_needed`). |
| `graphicTiming`, `cognitiveLoad` | Check early, late or short reveals and moments where speech, text and movement compete for attention. |
| `discrepancy`, `suggestion` | Verify each problem in playback before deciding whether to change the edit. |

For example, if line 3 promises a result and shows only a title, check `evidence` for `missing`. A `matched` voice line alone cannot establish that the result appears. An incomplete, duplicated or invalid set of rows fails the review. Passing validation confirms the structure only. It cannot verify the model's interpretation.

Python callers use `gemini_review.review(video, allow_upload=True)`. For a combined report after approval, use `film_review.py VIDEO.mp4 --gemini-upload --out NEW_DIRECTORY`. Each command makes a separate request, so choose just one per approved review.
