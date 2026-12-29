# Clip audio effects

Open a local v2 project and select an unlocked audio clip or a video with sound.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/studio.py" "edit/project.json" --open
```

Choose **Инструменты → Звук → Эквалайзер и эффекты звука**. Set the 100 Hz, 1 kHz and 8 kHz bands, high-pass and low-pass cutoffs, compressor ratio, threshold, attack and release. A cutoff of zero bypasses that filter. A ratio of 1 bypasses compression. Reverb uses a generated decaying room impulse. Echo adds two repeats at the chosen delay and twice that delay.

Use **До** and **После** to compare up to eight seconds from the playhead or clip start. Preview solos this source at clip speed before volume, fades and track mixing. **Применить** replaces just this clip in one undoable edit. Reopen the panel to adjust the dry source or choose **Убрать эффекты**. Save the project normally.

FFmpeg processes the entire first audio stream at 48 kHz stereo. The source must be at most 24 hours long. The first video stream is copied without re-encoding. Additional streams are omitted. Reverb needs FFmpeg with `afir` and `irnorm`. Effects precede timeline cuts, so earlier sound can carry into a cut and tails stop at the clip end.

Keep the project's `.reel-studio` directory with the JSON. Applying creates full-length media there and retains a registered dry copy for external sources. After reopening, reset can use that copy when the original path is outside the current library. Preview files are temporary. Budget disk space for each applied version.
