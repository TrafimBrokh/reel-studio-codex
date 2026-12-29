# Keep captions clear of faces

Run after adding native text captions or transparent [karaoke](karaoke.md) plates. Use macOS with Swift command line tools, FFmpeg and Pillow.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/caption_position.py" highlighted/project.json --out highlighted/placed.json
python3 -B "$S/timeline.py" render highlighted/placed.json --out placed-export
```

By default a temporary silent proxy shows visible tracks, crops, cuts and transforms before captions. Local Apple Vision samples it about six times per second. To skip the proxy, supply `--video aligned.mov` only if the video already shows that exact framing and timing. For quick movement increase `--samples` up to the project fps.

The new project references the original assets. It adjusts `y` on native text marked `caption` and contain-fit images marked `karaoke`. Keep the plates directory. Remove rotation and existing vertical animation on captions first. Positions favour the original height and stay still when possible. A moving face can trigger a one-frame position change. Other keyframes remain intact.

Review the output, especially fast cuts and crowds. Detections can miss faces between samples. `framesWithFaces` counts positive samples and `remainingOverlaps` counts unavoidable face and caption overlaps at sample times. The positioning pass does not check other titles or overlapping subtitle tracks.
