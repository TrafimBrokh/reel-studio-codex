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
- **Minimal** puts one white label on the still. It uses `--sticker` (one line, up to 72 characters), falling back to the series label or headline.

Keep the whole output folder private for revisions. Each `cover-<style>.png` is 1080 × 1920. Use a new destination for every run.

## Pin the same moment across styles

```sh
python3 -B "$S/covers.py" raw.mov --at 7.5 --title "Wild North" \
  --series "EP 01" --accent '#FFF4D8' --out covers-v2
python3 -B "$S/covers.py" project.json --clip camera-a --at 1.2 \
  --font Arial --brand styles/channel.json --out covers-from-project
```

For a project, choose a visible video clip ID. The default takes the earliest visible video and breaks ties by lower track number. The whole raw file is considered, including material beyond project trims. Times start at the first displayed source frame. A pinned instant selects the frame on screen at that instant. `covers.json` distinguishes the requested second from the actual frame time and lists ranked scores. Check the recorded video filename when using a project.

A headline of up to 72 characters is required for raw input. A project can supply its first visible non-caption title, installed title font and text color, with the project name as a fallback. Keep the optional series label on one line within 32 characters. Shorter phrases read better. `--brand` takes the accent from a v1 brand kit or a built-in palette from `brandkit.py list`. It ignores logo assets. A requested font family must be installed locally. Check typography and glyphs after moving between machines.

## Match a series

Use an approved `decision.json`, a previous matched `covers.json` (its `match.actual` settings), or save all five fields below as `series.json`. Optionally add `"font": "Arial"` for an installed family.

```json
{"style":"minimal","accent":"#FFE24A","series":"EP 01","position":"bottom","tilt":3}
```

```sh
python3 -B "$S/covers.py" raw.mov --title "North at Dusk" --match series.json \
  --series "EP 02" --out covers-series
```

To compare by eye, add `--reference-image previous.png` alongside `--match`. Open `match-preview.jpg` with the previous image on the left and the target style on the right. Use a static local PNG, JPEG or WebP up to 16 MiB, 20 megapixels and 8192 pixels per side. Enter the settings yourself. The tool cannot infer fonts, wording or geometry from an image.

- Choose `editorial`, `bold` or `minimal`. Matching keeps the other available variants for comparison. Supply new wording and update the episode number yourself.
- `--position auto` uses face information when available. `top` and `bottom` force placement across styles and can cover faces. Only minimal uses `--tilt`, from −12 to 12 degrees (default 6, positive counterclockwise).
- Explicit flags override the reference. For accent, the order is `--accent`, `--brand`, reference, then saved or project settings. Check `covers.json` under `match` for `reference`, `actual`, `differences` and `ignored`. In this example the new episode label is an intentional change. Minimal ignores accent, the other styles ignore tilt, and automatic placement has no fixed target.

## Edit without the video

Keep `source.json` beside its numbered clean frame PNGs. Edit the headline, series or accent there, or pass overrides. To keep just one design, keep its object in the `variants` array. The optional `box` records a face to avoid as normalized x, y, width and height from the top left. Clear it with `null` to use default placement. Editing `at` changes the time label only. Use `--at` on the video to extract a different moment.

```sh
python3 -B "$S/covers.py" --source covers-v2/source.json \
  --title "North at Dusk" --series "EP 02" --out covers-v3
```

Saved settings include the sticker. Pass `--sticker ''` to restore the series or headline fallback. A new `--match` replaces the series and clears the old sticker unless overridden. Pass `--reference-image` again to rebuild the comparison board.

## Record a choice

Compare the full-size PNGs with `mobile.jpg`. Once the creator has picked a style or delegated the choice, record it explicitly. Use the actual reason for that frame (optional, up to 500 printable characters). Selection requires the original static RGB PNG without added metadata. If the source or PNG changed, render again before choosing.

```sh
python3 -B "$S/cover_select.py" covers-series/covers.json --style minimal \
  --reason "The lower label leaves the ridge visible in the square crop." --out selected
```

Deliver `selected/cover.png`. Keep `selected/decision.json` private with the source time, style, settings, optional reason and SHA-256 digest. Older reports without a digest cannot verify the original image (`provenance.imageHashChecked` is false). Reuse `--match selected/decision.json` on a later episode. A cover choice alone gives no permission to post.

## How frames are ranked

Sample 1–24 frames across a local MOV, MP4, M4V, WebM or MKV of up to 30 minutes, 240,000 frames and 8192 pixels per side. The center crop can lose off-center subjects in landscape video. Rank detail, contrast and exposure on the portrait crop. On macOS with Swift and Vision, favor a sharp largest face and use available capture quality and eyelid separation as extra hints. Use `--no-vision` for image-only scoring. The report indicates whether the helper ran. Missing detections leave the image score unchanged.

Automatic designs may show different moments. Additional picks must be at least one sixth of the duration apart and score at least 85% of the top result. Near-duplicate thumbnails are skipped, so a strong frame can repeat across styles. Noise can look sharp and landmarks can miss a blink. Very tight faces may overlap the lettering. Review every proposed image before sharing. All processing is local with FFmpeg and Pillow. No external generation, account access or upload is involved.
