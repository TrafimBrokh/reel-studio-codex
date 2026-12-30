# Lift a background track at the reveal

Start with a [v2 timeline](timeline.md) and an authorized local recording. Clear any solo settings and leave a track free of clips and mixer settings. For a new original instrumental, follow the [Sound workflow](score.md) through generation and use the resulting WAV here. Skip `score.py apply` to avoid adding the same soundtrack twice.

## Set the timing

Choose `--climax` by watching the edit. In this 12-second example the reveal lands at 8.5 seconds. Only `--offset` uses the recording's clock. Starting two seconds into the recording requires at least 14 seconds of audio. The tool changes gain and leaves the timing of beats and cuts intact.

To lower the bed during speech, save the following as `edit/words.json` or use the `words.json` from [short captions](short-captions.md). Sort words by start time in seconds **after** cuts and speed changes. Omit `--words` to skip dialogue ducking. The tool does no speech detection.

```json
[
  {"text": "Watch", "start": 6.40, "end": 6.80},
  {"text": "closely.", "start": 6.90, "end": 7.45}
]
```

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/story_mix.py" edit/project.json --bed audio/bed.wav \
  --offset 2 --climax 8.5 --words edit/words.json \
  --bed-db -18 --accent-db 4 --duck-db 8 --preview --out work/mix
python3 -B "$S/timeline.py" check work/mix/project.json
```

The example uses the default gains. The bed fades in to −18 dB relative to the recording, rises to −14 dB at the reveal and settles to −21 dB before fading out. If a word covers the reveal, the 8 dB reduction brings that point to −22 dB.

| Option | Range in dB | Effect |
| --- | --- | --- |
| `--bed-db` | −80 to 0 | Sets the background level. |
| `--accent-db` | 0 to 12 | Raises the level at the reveal. The bed plus this lift must stay at or below 0 dB. |
| `--duck-db` | 0 to 40 | Subtracts this amount during speech, including during the reveal. |

## Review the mix

- Listen to `work/mix/preview.wav` for clear consonants, the lift and the final fade. The bed starts dipping 100 ms before speech and recovers over 280 ms. Gaps of up to 380 ms between words stay ducked to avoid pumping. The tool accepts up to 10,000 words forming at most 200 phrases after merging those gaps.
- Check `story-mix.json` for dialogue times and gain points. A `null` dB value means silence. The new `project.json` holds editable [volume keyframes](automation.md) on the separate `story-bed` clip. Keep the recording and original media in place. To compare settings, start from the original project and choose a fresh output directory.
- Render without `--duck` to avoid a second reduction during speech. For a [producer draft](producer.md), pass the mixed project to `finish --project`. If the draft used `--keep-audio`, review a fresh draft with the new bed first.

## Python

With the scripts directory on the Python import path, pass the edit duration, reveal time and optional speech intervals in seconds to `build_envelope`. It returns ordered points such as `{"time": 8.5, "db": -14.0}`, with `None` for silence. `keyframes` converts those points to linear volume values for a clip starting at timeline zero.

```python
from story_envelope import build_envelope, keyframes

points = build_envelope(12, 8.5, [(6.4, 6.8), (6.9, 7.45)])
volume_keys = keyframes(points)
```
