# Local edit

Run commands in the selected project. Set `SKILL_DIR` to the absolute folder containing this skill. Example variables below refer to one project and a fresh working directory.

```sh
S="$SKILL_DIR/scripts"
VIDEO="$PWD/input.mov"
D="$PWD/marketing/reels/intro"
mkdir -p "$D"
python3 "$S/reel.py" plan "$VIDEO" -o "$D/plan.json"
```

The planner uses FFmpeg silence detection on the first audio stream. Defaults are `--db -35 --gap 0.5 --pad 0.10` in dB and seconds. Use a more negative threshold if words are cut. The default protects the beginning and end of speech. For a music-led edit, an intentional pause, or a request to add captions only, use `--no-cut` or adjust `keep` manually. Silent videos retain their full duration.

## Dialogue and decisions

Use a supplied transcript where available. To create one locally, run the following command. For a known spoken language add e.g. `--language ru` or `--language en`.

```sh
python3 "$S/transcribe.py" "$VIDEO" --out "$D/script.md" --srt "$D/raw.srt"
```

On an unprepared machine, `sh "$S/setup-speech.sh"` installs faster-whisper in an isolated environment and downloads the multilingual base model. The recognizer works offline after setup. If recognition is unavailable, the edit can proceed with supplied SRT or without captions. State what is missing.

Review names, product terms and numbers. To remove a repeated take or a filler, verify the words and timing first. Edit the raw SRT to omit deleted words from cues that straddle a cut. Preserve intentional pauses and responses.

Edit `plan.json` before export. Keep the generated source and metadata. `keep` is a list of [start, end] ranges in original seconds, chronological and non-overlapping. `inserts` are muted local cutaways on the **edited** timeline. Paths are absolute or relative to the plan file. For example, change just these keys for an appropriate recording.

```json
{
  "keep": [[0.1, 2.5], [3.7, 7.0]],
  "inserts": [{"path":"demo.mp4", "at":2.1, "duration":1.2, "offset":0.3}]
}
```

This places 1.2 seconds from the insert starting 0.3 s into it. For JPEG, PNG or WebP use zero offset. Inserts cover the canvas with a centre crop. Check they illustrate the words and keep critical information in frame. Narration continues under the insert. Subtitle cues are drawn on top.

## Export and review

```sh
python3 "$S/reel.py" render "$D/plan.json" --captions "$D/raw.srt" \
  --size 1080x1920 --fit cover -o "$D/v1"
python3 "$S/reel.py" review "$D/v1/export.mp4" --plan "$D/v1/plan.json" -o "$D/v1/check"
```

- Omit `--size` to keep source dimensions. Choose `--fit cover` only if centre cropping keeps the subject, otherwise `--fit contain` preserves the whole picture with black padding. Export is SDR-oriented H.264, 30 fps with AAC when audio exists. Check HDR, anamorphic footage and unusual rotation manually.
- Omit `--captions` for a clean render. `--captions` retimes original SRT. Use `--final-captions` only when text already follows the exported timeline. Never retime an edited SRT twice. `--sidecar-only` suppresses burned text. Provide UTF-8 SRT with non-overlapping cues. Split long lines into short phrases. Use `--font` with a bold TTF for extra scripts.
- For an authorized local soundtrack only, add `--music "/path/bed.wav" --music-db -22`. It loops, mixes under the narration and fades at the end. Check levels by listening.
- Each render needs a fresh directory. It saves `export.mp4`, `build.md`, the timeline `plan.json` and `captions.srt` when supplied. For revisions keep the original SRT and render options, including external music. Absolute paths in the plan are local working data.
- For review only, run `review` on the requested file. Omit `--plan` if unavailable. Inspect `review.json` and the corresponding JPEGs, especially both sides of each cut. The report checks decoding, black segments, silence and audio levels. Flags are candidates for inspection. Check the first seconds, speech clarity, caption placement, vertical framing, continuity and the closing beat. Verify sound and movement with playback or an available video tool before claiming they were reviewed. Record material issues and precise corrections in `review.md`. Re-export to a new version when needed.

## Thumbnail

```sh
python3 "$S/grab-frame.py" candidates "$VIDEO" --n 8 -o "$D/candidates"
python3 "$S/reel.py" cover "$VIDEO" --at 1.2 --size 1080x1920 --fit cover \
  --title "Day 1" -o "$D/v1/cover.png"
```

Inspect the candidates. Choose a sharp source frame with a clear subject. Replace the sample timestamp. Omit the title for a clean still or if the title would obscure the subject. Avoid extracting burned captions into the cover. For a still without resizing, `grab-frame.py at "$VIDEO" 1.2 -o "$D/still.png"` works directly.
