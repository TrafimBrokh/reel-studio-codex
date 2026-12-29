# Match a selected moment

Use a local video you can analyze. Apply just the title treatment or just the transition in a fresh copy. The project keeps its original duration, frame rate, words, source clips and audio. Use an incoming picture clip ID for a transition. Omit `--clip` for all titles or all touching picture pairs on each track.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/stylematch.py" example.mp4 --project edit.json --only text \
  --at 3.25 --clip title-1 --out work/titles
python3 -B "$S/stylematch.py" example.mp4 --project edit.json --only transition \
  --range 7.7:8.4 --clip shot-2 --out work/transition
python3 -B "$S/stylematch.py" A.mp4 product.mov detail.png --ref B.mp4 \
  --range 1:6 --range 2:8 --duration 12 --captions copy.srt --out work/mix
```

All times are seconds. For new edits `--duration` overrides the first reference or selected range length. One time or range applies to all videos. Repeat the flag once per video to use different moments. A single time supplies a static look. Use a range for pacing or the level contour of your own audio bed. For a new edit with `--only`, the tool aims for one equal slot per input and at least two for transitions. Use `--project` for exact control of existing cut points.

The center frame provides the title sample. Apple Vision finds the prominent line. Its words are used temporarily to compare shapes against installed upright fonts. Family, weight, size, position, color, outline and shadow are estimates. Check contrast and wrapping. The report retains measurements only. Text measurements use the existing text weights, with the strongest detected contributor supplying the face and decoration. The strongest available pacing contributor supplies the transition.

The detector examines up to 1.5 seconds around the center. A straight cut stays a cut. A dip or flash adds brightness keys. A dissolve adds a silent copy of the incoming shot over the end of the previous shot. Without sufficient preroll it reuses opening frames at quarter speed, which can show a jump. Existing brightness animations, moving titles, complex effects and busy backgrounds can interfere. Inspect the result before export.
