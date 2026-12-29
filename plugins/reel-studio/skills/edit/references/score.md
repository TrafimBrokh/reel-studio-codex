# Original soundtrack with Sound

Use the requested musical mood and the timing of the current edit. For a supplied recording or authorized library track, skip generation and go straight to **Apply**. Keep the edit and media local. The Python helper makes no network calls.

## Prepare and generate in Codex

For a requested original instrumental, use the Sound plugin skill `audiogen:generate-audio`. Follow its current guidance on authorization, saving, recovery and delivery. Keep the brief focused on original musical qualities such as tempo, instruments, dynamics and mood. Avoid identifying details, protected melodies or references to a song to reproduce.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/score.py" prepare edit/project.json \
  --prompt "Calm, 90 BPM, warm bass and brushed drums, brighter lift near the end" \
  --out work/score-brief
```

Read `work/score-brief/request.json` and review the prompt for private material. In Codex, call Sound's `generate_audio` once with its `caption` and `seconds` fields. Only the approved text and timing go to Sound. No media upload is needed. The brief includes up to twelve visual clip starts as suggested accents, with all times in `timing.json`. Generated accents can differ from these suggestions. For cuts over 180 seconds use the Sound skill's long-form workflow. Keep the matching WAV and continuation file together in a private folder. Use the actual WAV path in the next step. If Sound is unavailable or generation fails, report that and keep the original edit intact.

## Apply

```sh
python3 -B "$S/score.py" apply edit/project.json work/score.wav \
  --gain-db -18 --fade 0.35 --preview --out work/scored
python3 -B "$S/timeline.py" render work/scored/project.json --duck --out work/scored-export
```

The command creates a duration-matched stereo 48 kHz WAV and adds it to a new copy of the project on a free track. It trims long recordings and pads rounding differences up to 110 ms. For shorter assets, use a complete recording or explicitly pass `--loop` for a seamless loop. Gain and fades remain editable. Existing audio remains in the project.

`--preview` writes `mix.wav`. Both this preview and the render with `--duck` lower standalone audio in response to sound on video tracks. Separate voiceover tracks are also reduced, so omit ducking and manually balance the mix if narration is a separate audio file. Listen for intelligibility, unintended overlaps and the final cut. For automatic cutting to an existing track see [beat sync](beats.md).
