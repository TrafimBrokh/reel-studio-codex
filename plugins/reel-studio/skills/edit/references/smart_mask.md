# Smart Mask

In Studio select an unlocked video clip and open **Графика → Умная маска**. Click inside one subject on the first frame of the trimmed source. Check the transparent preview on the right, then choose **Отследить и применить**. The editor replaces the selected clip with a new ProRes layer, keeps its timing and transforms, and supports undo. Split the shot first to start on a different frame.

For the CLI, set `SKILL_DIR` to the directory containing SKILL.md. Choose fresh paths.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/smart_mask.py" "two subjects.mp4" --start 2 --duration 4 --point 0.27 0.45 -o preview.png
python3 "$S/smart_mask.py" "two subjects.mp4" --start 2 --duration 4 --point 0.27 0.45 --fps 30 -o subject.mov
```

- Coordinates are fractions of upright source width and height from the top left. Time is in seconds. PNG renders just the first frame. MOV uses straight alpha, source dimensions, 30 fps by default and AAC audio when available. ProRes files can be large.
- Requires macOS 14+, Xcode Command Line Tools with a compatible SDK, FFmpeg and ffprobe. Processing stays local. Use a single continuous SDR shot with square pixels, 2–36,000 frames, up to 16 megapixels and 8192 pixels per side.
- [Apple Vision](https://developer.apple.com/videos/play/wwdc2023/10176/) generates soft contours. The tracker associates connected regions by motion, overlap, size and colour. A background click or lost match stops export. Nearby subjects can merge, occlusion can split a subject and fast movement can cause flicker or an identity switch. Review the full clip over a contrasting background. Split and select again where necessary.
