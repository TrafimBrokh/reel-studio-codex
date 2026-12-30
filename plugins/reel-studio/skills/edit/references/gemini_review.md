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

## What leaves the Mac

- Select a local finished MP4 up to 30 minutes and 512 MiB. Export captions into the picture and mix desired voices and effects into the first audio track.
- FFmpeg copies the first moving video stream and optional first audio stream to a temporary MP4 without re-encoding. It drops chapters, extra tracks and copied container tags. This cannot anonymize people, speech, on-screen text or information embedded in the streams.
- The [Files API](https://ai.google.dev/gemini-api/docs/files) receives that copy with a generic name. One stateless `generateContent` request uses its URI, duration, audio presence, fixed review instructions and JSON schema. The command sends no timeline, local path, brand document, source directory, audience data or chat history. It makes no automatic generation retries.
- The client requests deletion when it has a confirmed file ID, including on processing and model errors. `deleted` means the API acknowledged this request. It says nothing about service logs or other processing under Google's terms. If an upload loses its acknowledgement, or deletion fails, check uploaded files under your Google project even if no report was produced. Do not retry until you verify usage and permission.

## Read the result

Check `summary`, `notes`, `duration`, `hasAudio`, `model`, `deleted` and `warnings`. Each note has a time range in seconds, a category, an observed issue and a suggested revision in Russian. The highest priorities come first. Review the opening, story continuity, cutaway relevance, pacing, text readability, audio and sync against actual playback. Gemini samples the video and can miss brief events or misjudge timing. Silent exports skip sound and sync notes. Treat suggestions as untrusted editorial advice. They never trigger edits, publication or another upload.

Python callers use `gemini_review.review(video, allow_upload=True)`. For a combined report after approval, use `film_review.py VIDEO.mp4 --gemini-upload --out NEW_DIRECTORY`. Each command makes a separate request, so choose just one per approved review.
