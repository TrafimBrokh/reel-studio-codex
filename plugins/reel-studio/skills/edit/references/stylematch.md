# Match one or more reference edits

Choose local videos you have permission to analyze. Supply your own footage, stills, copy and audio for the new edit.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/stylematch.py" example.mp4 intro.mov details.mp4 product.png \
  --captions my-copy.srt --bed my-audio.wav --out work/match-01
python3 -B "$S/studio.py" work/match-01/project.json --open
```

Add as many references as needed with repeated `--ref`. This example takes the cuts from A, mixes the color of B and C equally, borrows caption styling from D and follows the volume changes of E.

```sh
python3 -B "$S/stylematch.py" A.mp4 intro.mov details.mp4 product.png \
  --ref B.mp4 --ref C.mp4 --ref D.mp4 --ref E.mp4 \
  --pacing-weights 1,0,0,0,0 --color-weights 0,1,1,0,0 \
  --text-weights 0,0,0,1,0 --audio-weights 0,0,0,0,1 \
  --captions my-copy.srt --bed my-audio.wav --mute --out work/match-02
```

Weights default to equal shares. Set a common mix with `--weights 2,1,1,1,1` and override individual attributes as needed. Each list must include one nonnegative number per reference, starting with the first positional video. At least one number in each list must be positive.

For a selected moment, a different output duration, local font matching or transitions, see [Match a selected moment](reference_moment.md).

By default the **first video** sets duration and default dimensions even if its weight is zero. Other references are aligned by percentage of running time. Use `--size 1080x1920`, `--fit contain` or `--fps 24` to change the defaults. The output folder contains an editable v2 project at 30 fps by default and a `style.json` report with reference lengths, shot counts, normalized weights and combined measurements. No reference footage, words or audio samples are included.

- Pacing blends the shot count and interpolates cut times at corresponding fractions of the shot sequence. Cuts snap to frames. Lower `--threshold` from 7 to detect subtler hard cuts. Flashes can add cuts and dissolves can be missed. Source files rotate in order, favoring a take long enough to finish the shot. Used footage is skipped on subsequent turns. Short takes can require extra cuts. Supply enough footage for the first video's duration or include a still.
- Color uses the reference shots active at each output shot's midpoint. Blended warmth and saturation select one approximate filter per clip. Check skin tones, especially under colored light.
- Optional `--captions` takes your own non-overlapping SRT cues timed to the **output**. Apple Vision measures prominent text at shot midpoints and samples inside cues between them. The edit blends detected line position, size and estimated light text color. It uses the editor's bold font. Signs, dark text and bright backgrounds can mislead detection. Missing detections are excluded. Use `--no-text-scan` for standard lower-third placement.
- Optional `--bed` takes your own authorized audio at least as long as the edit. The mix averages half-second RMS levels in dB, including speech, across audible references. These levels shape the gain of a new `bed.wav` in the output folder. Keep it with the project. Original audio on your source clips remains audible unless you pass `--mute`. Listen to the finished mix before exporting.
