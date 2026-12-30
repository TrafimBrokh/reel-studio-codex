# Pick a clean frame and build a cover

Use the raw camera file. Titles, subtitles and effects layered on a project are skipped. Graphics already baked into the video stay visible. Use the approved headline, series spelling and episode number. Leave out `--series` for a standalone post.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/covers.py" raw.mov --title "Wild North" --series "EP 01" \
  --brand sandstone --samples 12 --out covers-v1
```

Open `candidates.jpg` first. Each tile lists the candidate number, original seconds and score out of 100. Look for an expressive moment, clear subject, clean background and room for the label. Inspect `mobile.jpg` for the full portrait, centered 3:4 and square crops. Check actual app placement before posting. The board approximates crops and leaves out platform controls.

- **Editorial** pairs a serif headline with an optional series line.
- **Bold** uses an uppercase headline and a contrasting color block.
- **Minimal** puts a single tilted white label on the still. It uses the series text if supplied and the headline otherwise.

Keep only the preferred `cover-editorial.png`, `cover-bold.png` or `cover-minimal.png` for delivery. Each is a 1080 × 1920 image. Keep the rest of the folder private for revisions. Every run creates a fresh directory.

## Pin the same moment across styles

```sh
python3 -B "$S/covers.py" raw.mov --at 7.5 --title "Wild North" \
  --series "EP 01" --accent '#FFF4D8' --out covers-v2
python3 -B "$S/covers.py" project.json --clip camera-a --at 1.2 \
  --font Arial --brand styles/channel.json --out covers-from-project
```

For a project, choose a visible video clip ID. The default takes the earliest visible video and breaks ties by lower track number. The whole raw file is considered, including material beyond project trims. Times start at the first displayed source frame. A pinned instant selects the frame on screen at that instant. `covers.json` distinguishes the requested second from the actual frame time and lists ranked scores. Check the recorded video filename when using a project.

A headline of up to 72 characters is required for raw input. A project can supply its first visible non-caption title, installed title font and text color, with the project name as a fallback. Keep the optional series label within 32 characters. Shorter phrases read better. `--brand` takes the accent from a v1 brand kit or a built-in palette from `brandkit.py list`. It ignores logo assets. Explicit `--accent` wins. A requested font family must be installed locally. Check typography and glyphs after moving between machines because the renderer falls back to a local font if needed.

## Edit without the video

Keep `source.json` beside its numbered clean frame PNGs. Edit the headline, series or accent there, or pass overrides. To keep just one design, keep its object in the `variants` array. The optional `box` records a face to avoid as normalized x, y, width and height from the top left. Clear it with `null` to use default placement. Editing `at` changes the time label only. Use `--at` on the video to extract a different moment.

```sh
python3 -B "$S/covers.py" --source covers-v2/source.json \
  --title "North at Dusk" --series "EP 02" --out covers-v3
```

## How selection works

Sample 1–24 frames across a local MOV, MP4, M4V, WebM or MKV of up to 30 minutes, 240,000 frames and 8192 pixels per side. The center crop can lose off-center subjects in landscape video. Rank detail, contrast and exposure on the portrait crop. On macOS with Swift and Vision, favor a sharp largest face and use available capture quality and eyelid separation as extra hints. Use `--no-vision` for image-only scoring. The report indicates whether the helper ran. Missing detections leave the image score unchanged.

Automatic designs may show different moments. Additional picks must be at least one sixth of the duration apart and score at least 85% of the top result. Near-duplicate thumbnails are skipped, so a strong frame can repeat across styles. Noise can look sharp and landmarks can miss a blink. Very tight faces may overlap the lettering. Review every proposed image before sharing. All processing is local with FFmpeg and Pillow. No external generation, account access or upload is involved.
