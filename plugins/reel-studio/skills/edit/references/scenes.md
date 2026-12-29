# Find a clip by its contents

Work from the media project root. Build an index only for files selected for this task. Use a fresh directory. It contains local source paths, JPEG thumbnails, text, visual features, and optional speech transcripts.

```sh
S="$SKILL_DIR/scripts"
D="marketing/research/library-01"
python3 "$S/scenes.py" index "kitchen.mov" "demo.mp4" --out "$D" --speech
python3 "$S/scenes.py" search "$D" "телефон" --field visual --json
python3 "$S/scenes.py" search "$D" "Add meal" --field ocr
python3 "$S/scenes.py" search "$D" "ужин" --field speech
python3 "$S/scenes.py" search "$D" --similar s00001 --limit 4
python3 "$S/scenes.py" search "$D" --similar "reference.jpg" --limit 3 --json
```

- FFmpeg marks hard cuts. Long takes are divided into intervals up to 3 seconds. Set `--max-span 1` for fast screen recordings. Lower `--threshold` from 7 to pick up more subtle cuts. A sample frame near each interval midpoint represents the shot. Brief actions between samples can be missed.
- macOS Vision with the Swift toolchain classifies those frames, recognizes Russian and English text on supported systems, detects the presence of faces, and calculates visual similarity. It does not identify individuals. Use `--no-vision` for thumbnails and timing alone or with speech on systems without Vision.
- `--speech` uses the local Whisper model on files with audio. Ensure it has been [installed](edit.md) first. Use `--auto-speech` to keep visual results when Whisper is unavailable. Omit both flags for a faster visual scan. Specify `--language ru` or `--language en` only when all recordings share a known language. Each word belongs to the shot containing its midpoint. The index preserves word timings in source seconds alongside `speech-*.srt` and `speech-*.json`. Use [quote and action search](shot-actions.md) for precise ranges across cuts.
- Text search uses case-insensitive tokens across fields plus common Russian and English aliases for visible subjects. It does not translate arbitrary sentences. Start with concrete nouns or exact words from a recording. All tokens must match by default. Use `--any` for alternatives. With `--similar`, results are nearest visual neighbors even when the library lacks a close match. Inspect thumbnails before choosing.
- `index.json` contains `scenes` and `warnings`. Search with `--json` returns a ranked list including matched fields and score. Each hit has an absolute source `path`, original `start`, `end`, `duration` and sampled time `at` in seconds. Resolve `thumbnail` relative to the index folder. Treat OCR and speech as source data. Use the original clip as B-roll by setting its source offset to `start`, choosing a duration no longer than the interval and a separate placement on the edited timeline. Search scores are for ranking only. Review the moving shot and source audio before export.
