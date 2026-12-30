# Adaptive opening

Use this local option when the first five seconds should follow the recorded speech and picture. Start with a [talking-head assembly](auto_edit.md#word-timed-talking-head) and approved media. The optional opening pass runs after the dialogue cuts. It preserves their timing and audio.

```sh
python3 -B "$S/producer.py" draft host.mov --brief 'vertical, 30 fps' \
  --talking-head --words host.words.json --adaptive-opening \
  --broll harbor.mov --broll bridge.mov --out story
```

The same flags work with `auto_edit.py`. Omit `--words` for installed local recognition. Both modes require timed words. An SRT alone cannot drive the opening. New inserts never cover the first three seconds or the last second. Confirm the speaker is already visible there.

- **Calm** keeps the speaker through second five. It applies to intimate delivery, sparse speech, a sustained pause, an existing opening picture overlay or an already busy source. An explicit `--rapid-opening` selects the classic fast timing through second seven. With adaptation, `--intimate` takes precedence.
- **Steady** keeps normal [word-locked placement](broll.md#word-locked-inserts). A filename can suggest a normal insert. Check that its subject matches the spoken word.
- **Fast** can add two short silent inserts between seconds three and five when at least 2.7 words per second and two distinct visual matches support the change. It checks available time, source reuse and coverage. Filenames alone cannot trigger automatic acceleration.
- **Punch** is a small reversible scale change, up to 1.05, on a still, unoccupied speaker shot. It requires timed speech, no competing opening insert and safe margins on three locally sampled frames. A missing or ambiguous face result skips this change. Use `--basic` to disable Vision and the punch-in. The editor still measures picture activity with FFmpeg.

Open `story/assembly/review.json`, or `review.json` for auto edit. Under `broll.opening`, inspect `mode`, `reasons`, `speech`, `activity`, `candidates`, `inserts` and `zoomApplied`. The mode describes the intended pacing. The insert count and clip list show what fit. Word gaps reflect transcript coverage. Activity estimates average picture changes at four samples per second, excluding timeline joins. Lighting changes can look like motion. Brief or periodic movements may be missed. Unknown activity cannot justify a zoom.

Review the clean story first. Check the full layered project and final render for cut timing, framing, subtitles and face visibility. Sampled geometry cannot establish identity or visibility between samples. Keep the original media and review files private.
