# From a brief to a local rough cut

Use local recordings in argument order. The default command transcribes sound with the [installed speech model](edit.md), ranks retakes, edits the dialogue, matches optional cutaways and renders a draft and checks the output. No uploads, publishing, model downloads or external assistants run.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/auto_edit.py" "first take.mov" "results.mp4" \
  --brief '30 seconds, topic "coffee", exclude "sponsor", 9:16, title "Morning", end with "pouring"' \
  --broll "coffee beans.mp4" --broll "pouring.mov" --out "morning cut"
python3 -B "$S/studio.py" "morning cut/project.json" --open
```

For a draft without rendering, supply original UTF-8 SRT files in the same order as the primary recordings. Omit trailing SRTs or pass `--srt -` to transcribe that recording locally. Use `--language ru` or `--language en` to specify the recognizer language.

```sh
python3 -B "$S/auto_edit.py" "первый.mp4" "второй.mp4" \
  --srt "первый.srt" --srt "второй.srt" --broll "чашка.mp4" \
  --brief '25 секунд, тема «кофе», исключи «реклама», 25 fps, заверши кадром «чашка»' \
  --no-render --out "черновик"
```

- Quote the topic, excluded phrases and closing action as shown or use `--topic`, repeated `--exclude` and `--end-with`. Matching uses word overlap and visual labels. Unrecognized prose can be ignored. Verify translations, negations, names, figures and any deliberate repeats.
- [Take scoring](takes.md) compares nearby retakes within each recording using sound, text and sampled frames. [Highlight selection](highlights.md) retains complete passages in source order. The runtime is a ceiling in speech mode, default 60 seconds. A missing topic or an impossible duration stops selection. Original captions follow cuts unless the brief says `no captions`. The [director](director.md) controls aspect, fps, order, fit, color, zoom, fade, source volume, title and CTA. Speech plays at normal speed.
- Silent videos and repeated `--broll` inputs supply muted inserts. A closing shot overlays up to two seconds of the ending while preserving the original dialogue. [Visual search](scenes.md) samples shots and can miss actions. `--basic` skips Vision and CLIP. A filename match is a fallback candidate. An unmatched request leaves the original ending and a warning.
- With no detected speech, or with `--no-speech`, the offline director uses the primary footage. If Whisper is unavailable, supply SRT or explicitly choose this mode. Stills work in director mode only. Supply up to 16 primary visuals and 16 distinct video cutaways. Keep the edit at or below 512 clips including captions.
- Choose a fresh directory. Inspect `project.json`, `captions.srt` when enabled, private `review.json` with takes, cuts and matches, and [`brief.json`](brief_report.md) with requirement checks. An exact-duration check can flag a shorter dialogue cut. Keep media in place. Rendering uses macOS, Swift, Pillow and FFmpeg. Use `--size 720x1280` for a smaller canvas and export. Review `export/export.mp4`, `check/review.json` and sampled frames before sharing.
