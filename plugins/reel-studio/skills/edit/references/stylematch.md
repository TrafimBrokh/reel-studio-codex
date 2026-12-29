# Match a reference edit

Use a local video the user has permission to analyze. Supply different source clips or stills to feature in the new edit.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/stylematch.py" example.mp4 intro.mov details.mp4 product.png \
  --captions my-copy.srt --bed my-audio.wav --out work/match-01
python3 -B "$S/studio.py" work/match-01/project.json --open
```

The new folder contains an editable 30 fps project and a measurement report, `style.json`. The reference contributes timing, color statistics, approximate text placement and a loudness contour. Its footage, words and audio are excluded. Review and adjust the result before rendering.

- The editor samples hard cuts and borrows their spacing. Lower `--threshold` from 7 to detect subtler cuts. Flashes can trigger extra cuts and dissolves can be missed. Source files rotate in order, favoring a take long enough to finish the shot. Used footage is skipped on subsequent turns. When all takes are short a shot may need extra cuts. Supply enough footage for the reference duration or include a still.
- Output follows the reference dimensions. Use `--size 1080x1920` to override or `--fit contain` to avoid a centered crop. A midpoint sample selects one approximate filter per clip based on warmth and saturation. Check skin tones, especially under colored light.
- Optional `--captions` takes your own SRT timed to the **output**. Apple Vision measures the largest line of text in each sample and estimates its placement and size. Signs and titles may be mistaken for subtitles. Use `--no-text-scan` for standard lower-third placement.
- Optional `--bed` takes your own authorized audio at least as long as the edit. The reference's half-second RMS levels, including speech, control the relative gain of a new `bed.wav` in the output folder. Keep it with the project. Original audio on your source clips remains audible unless you pass `--mute`. Listen to the finished mix.
