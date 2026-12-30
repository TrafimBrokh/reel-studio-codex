# Repair a copy of an exported video

Use the original, trusted v2 timeline with every input file still available and the full export at the project's canvas size and frame rate. Close the editor or save a snapshot first. On a Mac with FFmpeg, Pillow and the Swift command line tools, choose a fresh output directory.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/visual_repair.py" "edit/export/export.mp4" "edit/project.json" \
  --out "edit/repaired"
python3 -B "$S/studio.py" "edit/repaired/project.json" --open
```

The first command scans the actual movie, checks it against the project and applies conservative corrections to a new copy. Add `--faces` to include local Apple Vision face checks. Repeat `--lock 0`, `--lock 2` and so on to protect zero-based tracks. Browser locks last for that editor session and must be specified separately on the command line.

- For an unsafe or clipped static native title, the tool finds the closest anchor within Studio's safe guides. It considers simultaneous titles and can reduce scale to 60% of the starting value if needed. Overlapping titles can move separately. Keyframed, rotated, masked, grouped motion and locked titles stay as authored. Words, fonts and timings stay intact.
- A title covering a face can move vertically when the detector found a clear alternative for the sampled frames. Face samples may miss a person between observations. Check the full shot. Burned-in words and caption bitmaps need manual review.
- For a gap of at most three frames and 100 milliseconds, the tool can extend a neighboring plain shot on the same track into the uncovered interval. The extension requires available original footage or an opaque still and cannot add audible material. A marker at the gap protects it. Review these edits because they can reveal previously trimmed frames.
- Luminance changes, freezes, flashes and blur can be intentional. They remain findings for the editor. Free-form model suggestions cannot trigger edits.

## Compare both versions

The original movie and project remain untouched. `project.json` in the new directory keeps native settings and relative references to the original media. Keep the source project, media and its private `.reel-studio` directory in place. The copy does not duplicate the original editor's history, media library, private fonts or effect recipes. Use the original project to reopen those tools.

Check `before/report.json` and `repair.json` for timecodes, old and new values, and skipped changes. With no safe change, the result is `unchanged` and the script skips rendering. Otherwise it produces `export/export.mp4` at project settings and analyzes that file again in `after/report.json`. When the original scan flagged face and title collisions, `afterFaces` contains new face checks. Read remaining warnings and play the result before delivery. The command renders at default MP4 export settings. Reapply custom compression, audio ducking or other export overrides separately.

A matching duration, frame rate and canvas cannot prove two files came from the same edit. Verify the pair beforehand. The Python entry point `visual_repair.repair(video, project, out, *, report=None, locked=(), faces=False)` accepts a precomputed local report for that same pair. In this case the caller retains the original evidence. Use the returned relative `project` and `video` paths inside `out`. A null `video` means no additional render.
