# Cut clips to a supplied audio track

Use an authorized local audio file and local video or image files. Run from the footage directory with a fresh project filename. The command keeps one continuous soundtrack, mutes shot audio and places editable cuts on the nearest frame.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/beats.py" bed.wav wide.mov close.mp4 portrait.jpg \
  --start 3 --duration 15 --stride 2 --pace 8:1 --out edit/pulse.json
python3 -B "$S/studio.py" edit/pulse.json --open
```

This example starts three seconds into the audio. It cuts on every second accent, then every accent starting eight seconds into the edit. The count starts on the first detected accent and resets at each `--pace SECONDS:STRIDE` change. Very short shots at the ends are avoided. Use `--fit contain` to preserve the entire image or the default center crop for a full canvas. Change the default vertical canvas with `--size 1920x1080`.

To pick windows from a [scene index](scenes.md), use a directory or its index.json file. Omit the query for all scenes.

```sh
python3 -B "$S/beats.py" bed.wav --index shots --query "lake" \
  --duration 12 --stride 2 --reuse -o edit/lake.json
```

The planner rotates through inputs and advances each video window's source offset. Stills can recur. By default a video window cannot repeat. Use `--reuse` to allow a restart once no remaining window fits. If no single shot is long enough, provide more footage or decrease the stride.

The detector measures bass and higher-frequency attacks, favors repeated pulses and adapts to changing tempo. Increase `--strength` (0–1, default 0.30) to skip weak accents or `--min-gap` (seconds, default 0.28) to skip rapid subdivisions. A clear pulse works best. Syncopation, talking, ambient music and quiet passages can produce missed or extra beats. Check the original project's `beatSync.pulses` in seconds and `cutFrames` in frames against playback. These are a record of the first cut and do not follow later manual changes. Analyze up to 30 minutes at a time.

## Edit by section

In the editor, put a normal-speed audio clip on the timeline and import video or stills. Open **Монтаж по частям трека**. Choose the sources, enter the cutting instructions and click **Рассчитать** to inspect the proposed sections. **Применить** adds muted shots above the existing picture and below text if a free track is available. Voice clips and other edits keep their timing. An ending instruction trims only the selected audio and this new layer. Other clips can extend beyond that point.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/beats.py" bed.wav wide.mov close.mp4 portrait.jpg \
  --prompt "chorus every beat, verse every 4, hold the drop, finish on the last accent" \
  --dialogue interview.mov --fps 25 --out edit/sections.json
```

- Use `--smart` for automatic pacing. A prompt also enables it. The defaults cut every four beats in verses and every beat elsewhere. Keep manual `--pace` and `--stride` for separate edits.
- Give one short rule per comma-separated phrase. For example, `в припеве по каждой доле, реже в куплете, закончить на последнем акценте`. Use `every 2` through `every 64`, `downbeats` for bar starts or `hold` for one continuous shot per section. If several rules apply, repeat takes priority, then drop, then verse or chorus, then a general rule.
- The final accent instruction or `--end-on-accent` keeps the video frame containing the last detected attack and removes the remaining tail. Optional `--dialogue` takes one continuous voice track from the start of an audio or video recording, up to the length of the edit. The bed defaults to 25% with dialogue. Override it with `--volume`.
- Check `beatSync.sections` for estimated boundaries, energy, label basis, drops, one-based `repeatOf` and stride (zero means hold). Times and frame indices are relative to the selected audio clip. `unmatched` lists requested sections the detector could not find.

These are estimates from bar energy, bass balance, sustain and repeated accent patterns. The detector assumes four beats per bar unless you set `--meter` to 2, 3 or 6. It can mistake a loud verse for a chorus or miss a boundary in a quiet, irregular or heavily compressed track. A uniform passage stays marked `steady`. Review the cut before export.
