# Local sound effects

Generate a new stereo 48 kHz WAV on the Mac. The library synthesizes non-musical noise and mechanical transients using Python. No recordings, external services or samples are required.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/sfx.py" list
python3 -B "$S/sfx.py" make whoosh -o "assets/sweep.wav" --duration 0.6 --seed 42 --gain-db -10
python3 -B "$S/studio.py" project.json --asset "assets/sweep.wav" --open
```

Choose `whoosh`, `click`, `shutter`, `wind`, `impact`, `paper`, `rain` or `switch`. A fixed seed makes a repeatable variation. Durations range from 0.05 to 30 seconds. The peak setting ranges from −60 to 0 dBFS and defaults to −6. Choose a new file for every variation.

Place the sound on a separate audio track. For a whoosh, align its loudest point near the middle with the visual change. Audition it under the dialogue and lower clip volume as needed. These are stylized effects. Use a licensed recording when documentary realism matters.
