# Follow a selected object

Use one continuous shot of square-pixel video. The tracker needs macOS, Swift command line tools, Pillow and FFmpeg. Set `S="$SKILL_DIR/scripts"`. Select the object in the first upright frame of the chosen segment. Supply left, top, width and height in fractions of the frame.

```sh
python3 -B "$S/track.py" shot.mov --start 2 --duration 4 \
  --box .25 .20 .16 .30 --label "Detail" --out edit/track
python3 -B "$S/timeline.py" render edit/track/project.json --out edit/preview
```

The example starts two seconds into the recording, 25% from the left and 20% from the top. The initial selection covers 16% of the image width and 30% of its height. Keep the box close to a distinctive object. Choose a new output directory.

- `project.json` contains the original shot with audio and a moving text clip with editable position keys. `analysis.json` records the estimated boxes and confidence at 30 fps. Times start at zero in the selected segment.
- `--blur` generates a separate feathered rectangular blur layer, saved as a transparent ProRes 4444 MOV. Add `--label` to include text as well. Keep the MOV beside the project. Changing text keys does not move the pre-rendered blur.
- Apple Vision estimates a box, not a silhouette. Check for drift, occlusion and fast motion. The worker stops if confidence falls below `--confidence` (default 0.35) or the center leaves the frame. Trim and reseed after a lost target. Tracking and blur cannot guarantee anonymity.
- Process at most 36,000 frames per run. Analysis uses up to 960 pixels on the longest side and a minimum box size of 8 analysis pixels per side. Export preserves the source aspect ratio up to the editor's canvas limits. Check storage before using blur on large shots.
