---
name: covers
description: "Choose a still frame, make vertical thumbnails for Reels, Shorts or TikTok, match an existing series, check mobile crops and record a cover choice. Для подбора кадра, создания и выбора обложек в стиле серии."
---

# Choose a cover

Use the creator's local footage and approved wording. If the title is open, write a few words in the video's language that describe a result the viewer will see. Match the channel's colours and series label when available. Keep the cover separate from the video timeline.

Set `SKILL_DIR` to the absolute path of the sibling `../edit` directory relative to this file. From the project directory, run [covers.py](../edit/scripts/covers.py) with Python 3, Pillow and FFmpeg. Use a fresh private output directory for each pass.

```sh
S="$SKILL_DIR/scripts"
python3 "${S}/covers.py" trail.mp4 --title "The hidden trail" --series "EP 01" --accent '#FBD85C' --samples 12 --out covers-01
```

With `project.json`, the tool uses the first visible video by default and can infer the title. Select another clip with `--clip ID`. Sampling covers the whole raw file, including material beyond the trim. See [cover options](../edit/references/covers.md) for branding and fonts. To choose a specific frame, pass `--at 1.50` in **source seconds**. For a timestamp from the finished edit, supply the exported video directly. Check for baked-in captions before adding a headline.

For a recurring series, use `--match selected/decision.json` from an earlier choice or [declare the reference settings](../edit/references/covers.md). Supply the new title and episode label. Compare `match.actual` with `match.reference` in `covers.json`. Add `--reference-image selected/cover.png` for a side-by-side `match-preview.jpg`. Forced `--position top` or `--position bottom` can obscure faces. Use `--tilt` and `--sticker` for the minimal design only.

1. Inspect `candidates.jpg` and read `covers.json` for each variant’s time and ranking. Sharpness, exposure, contrast and optional macOS Vision measurements help shortlist frames. Judge the subject and expression yourself. If the frame catches a blink, transition or unrelated shot, pick a better time and render again.
2. Open `mobile.jpg` and compare editorial, bold and minimal at phone size. Check that the headline or series label reads at a glance and the key detail stays visible in the 9:16, 3:4 and square crops. Inspect the chosen 1080×1920 PNG at full size for clipping and text over faces.
3. Keep `source.json` beside its numbered clean PNGs. For a shorter title, rerender those frames and recheck the crops.

```sh
python3 "${S}/covers.py" --source covers-01/source.json --title "Hidden trail" --out covers-02
```

Give a recommendation with the source timestamp and one visible reason. When the creator picks a style or asks you to choose, use [cover_select.py](../edit/scripts/cover_select.py) with the chosen report and style, e.g. `covers-02/covers.json --style bold --out selected`. Return the selected `cover.png`, comparison sheet and editable source locally. Keep `decision.json` beside the PNG for reuse. Never treat a style match or selection as approval to publish.

Hand the selected **directory** to [Publish kit](../publish-kit/SKILL.md) for a single source. For a recurring series, record the decision path, design settings and crop that constrained the choice in the episode notes. When reuse is requested, give the librarian the approved series treatment for a [brand note](../edit/references/creator_library.md). Recheck the next subject's face and title at each crop.
