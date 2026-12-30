# Find music for a cut

Use this local index when the creator has selected tracks for reuse. Include only audio they supplied or authorised for this project. The tool reads the listed files locally and downloads nothing. Keep the manifest, index and results private. The index and suggestions contain absolute paths.

## Index approved files

Save a UTF-8 array in `approved.json`. Replace the example with real local files and labels. Relative paths start at the folder containing the manifest. Set `licensed` to the JSON boolean `true` only after checking permission for the intended use. The tool cannot verify rights.

```json
[
  {
    "path": "audio/coast.wav",
    "title": "Coast at dawn",
    "moods": ["calm", "спокойно"],
    "tags": ["coast", "рассвет"],
    "energy": 0.3,
    "licensed": true
  }
]
```

Use regular audio files. A symlink, invalid metadata or missing approval can stop the entire import. By default, supply all six fields. Choose energy from 0 to 1, with higher values for more energetic tracks. The `moods` and `tags` arrays may be empty.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/music_library.py" index approved.json -o private/library-01
```

Keep the original audio in place. Reuse `private/library-01/music-library.json` across cuts covered by the same permission. Use a fresh output directory for every command.

## Estimate missing labels from audio

Opt in with `index --analyze` to measure approved tracks locally. In this mode you can omit `moods`, `energy` and `tags`. For example, save the following as `selected.json` next to `approved.json`.

```json
[
  {
    "path": "audio/coast.wav",
    "title": "Coast at dawn",
    "licensed": true
  }
]
```

```sh
python3 -B "$S/music_library.py" index selected.json --analyze -o private/measured-01
```

A nonempty `moods` list and a supplied `energy` value, including zero, each take precedence over estimates. Omitted or empty moods allow suggestions. Add your own topic tags to describe scenes. Check each track’s `sources` in `music-library.json` to see whether its moods and energy came from `manual` input or `analysis`.

The `analysis` object describes the first 90 seconds or less. Check `analyzedSeconds` before judging a later section of a long track. The `signal-v1` method uses FFmpeg to decode 16 kHz mono audio and measures the root mean square (RMS) level 50 times per second. Opposite stereo channels can cancel in this downmix. Check the original if it reports unexpected silence.

- `rmsDb` describes the average signal level. The energy estimate combines level (60%, scaled between −45 and −10 dBFS), pulse strength (25%) and brightness (15%).
- `tempoBpm` estimates the beat rate and stays `null` when no reliable pulse emerges. Check `tempoConfidence` and listen before cutting to that tempo.
- `intensityChange` compares the final third of the analysed excerpt with its opening third in dB. Positive values indicate a rise in level and negative values a fall.
- Review `moods`, `confidence` and `warnings` together. Silent, nearly silent or subsecond excerpts yield no automatic mood. Confidence describes the strength and duration of the signal. Even noise can receive labels. If an intro misrepresents the section you plan to use, listen to that section and enter your own labels in a fresh index.

The rules describe acoustic character. They cannot identify the creator's intent or guarantee a listener’s emotional response.

| Suggested mood | Signal rule |
| --- | --- |
| `calm` or `energetic` | Energy at most 0.48 with pulse under 0.45, or energy at least 0.58, respectively. |
| `bright` or `dark` | The relative strength of changes between adjacent samples reaches 0.40 or falls below 0.15. |
| `building` or `fading` | Over at least three seconds, the last third is at least 5 dB louder or quieter than the first. |
| `steady` | Over at least three seconds, the first and last thirds differ by less than 2 dB and the middle third stays within 2 dB of the overall level. |

## Shortlist candidates

```sh
python3 -B "$S/music_library.py" suggest private/library-01/music-library.json \
  --topic "coast рассвет" --mood calm --energy 0.3 --duration 30 --limit 5 \
  -o private/coast-01
```

Search recognises English and Russian mood terms in `--topic` and `--mood`. For example, `спокойно` matches `calm` and `нарастающий` matches `building`. It ignores case and treats `ё` and `е` alike. Include both languages in your own scene tags where useful.

```sh
python3 -B "$S/music_library.py" suggest private/measured-01/music-library.json \
  --topic "coast" --mood "спокойно" --duration 30 -o private/coast-02
```

Repeat `--mood` for additional preferences. `--duration` filters out tracks shorter than the requested seconds (0 to 86400, default 0). Include any planned start offset in that minimum. `--limit` caps suggestions at 1 to 100 tracks, default 5.

Open `music-suggestions.json` in the chosen output folder and review both lists.

- `matches` ranks eligible tracks from 0 to 100. Topic words count across titles, tags and moods. Requested mood words carry more weight and count only in moods. Energy rewards proximity to your target. Lower confidence reduces the contribution of inferred labels. Check `matched_topic` and `matched_moods` since even a zero score can appear. Listen to candidates under the narration.
- `stale` lists files excluded by path or SHA-256 checks and the reason for each exclusion. If a file moved or changed, verify it again, update the manifest and rebuild in a new directory. If no suitable track remains, keep the cut without music.

## Optional mix

For a 30-second edit, the following example places the musical lift at 12.5 seconds. Substitute the selected file and the actual payoff time. Listen to the preview and check the closing fade before rendering.

```sh
python3 -B "$S/story_mix.py" edit/project.json --bed audio/coast.wav \
  --climax 12.5 --preview --out private/coast-mix-01
```
