---
name: covers
description: "Choose a still frame, make vertical thumbnails for Reels, Shorts or TikTok, and check cover text and subject placement in mobile grid crops. Для выбора исходного кадра и создания обложек коротких видео."
---

# Choose a cover

Use the creator's local footage and approved wording. If the title is open, write a few words in the video's language that describe a result the viewer will see. Match the channel's colours and series label when available. Keep the cover separate from the video timeline.

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project directory, run [covers.py](../edit/scripts/covers.py) with Python 3, Pillow and FFmpeg. Use a fresh private output directory for each pass.

```sh
S="$SKILL_DIR/scripts"
python3 "${S}/covers.py" trail.mp4 --title "The hidden trail" --series "EP 01" --accent '#FBD85C' --samples 12 --out covers-01
```

With `project.json`, the tool uses the first visible video by default and can infer the title. Select another clip with `--clip ID`. Sampling covers the whole raw file, including material beyond the trim. See [cover options](../edit/references/covers.md) for branding and fonts. To choose a specific frame, pass `--at 1.50` in **source seconds**. For a timestamp from the finished edit, supply the exported video directly. Check for baked-in captions before adding a headline.

1. Inspect `candidates.jpg` and read `covers.json` for each variant’s time and ranking. Sharpness, exposure, contrast and optional macOS Vision measurements help shortlist frames. Judge the subject and expression yourself. If the frame catches a blink, transition or unrelated shot, pick a better time and render again.
2. Open `mobile.jpg` and compare editorial, bold and minimal at phone size. Check that the headline or series label reads at a glance and the key detail stays visible in the 9:16, 3:4 and square crops. Inspect the chosen 1080×1920 PNG at full size for clipping and text over faces.
3. Keep `source.json` beside its numbered clean PNGs. For a shorter title, rerender those frames and recheck the crops.

```sh
python3 "${S}/covers.py" --source covers-01/source.json --title "Hidden trail" --out covers-02
```

Return the chosen PNG, the comparison sheet and the editable source. Give the source timestamp and one visible reason for the choice. Keep the files local.
