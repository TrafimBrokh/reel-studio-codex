# Local background removal

Process short SDR clips using Apple Vision. The helper needs FFmpeg, ffprobe and Xcode Command Line Tools with a macOS 14+ SDK. It compiles a temporary native worker for each job and streams the frames locally. No credentials or media uploads are needed.

Run from the project directory with `SKILL_DIR` set to the absolute folder containing SKILL.md.

```sh
python3 "$SKILL_DIR/scripts/matte.py" presenter.mov --out layers/presenter.mov
python3 "$SKILL_DIR/scripts/matte.py" product.mp4 --mode object --out layers/product.mov
python3 "$SKILL_DIR/scripts/matte.py" presenter.mov --background '#162A34' --out preview.mp4
```

- Default `--mode person` uses a stateful people mask on macOS 12+. The default quality is `accurate`. For previews try `--quality balanced` or `fast`. Use `--mode object` on macOS 14+ to isolate all salient foreground subjects. Object mode can include people and may flicker between frames.
- MOV is a straight-alpha ProRes 4444 overlay with the input's upright dimensions, 30 fps and the first audio stream re-encoded as AAC when present. Put it above a background clip in the timeline and avoid mixing the same voice twice. For an opaque solid background, use `--background '#RRGGBB'` with a fresh MP4 path. Use even dimensions for MP4. Never overwrite an original.
- ProRes files can be large. Trim to the required interval first and check free space. Empty frames are transparent. If no frame covers at least 0.1% of the image with foreground opacity of 50% or more, the helper reports an error and does not publish an output file. A successful export only confirms that foreground was found somewhere.
- Inspect several frames against both a light and dark background, especially hair, rapid motion, motion blur, scene changes and hands holding products. Watch the foreground count on stderr. A person mask can miss props or pick up a nonhuman shape. Use object mode, a manual mask or the source footage when appropriate. For sensitive material, masking is not a privacy guarantee.

Inspect the matte itself with a new filename and a time inside the clip.

```sh
ffmpeg -v error -n -ss 0.3 -i layers/presenter.mov -vf alphaextract -frames:v 1 preview-alpha.png
```
