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

Use regular audio files. A symlink, invalid metadata or missing approval can stop the entire import. Choose energy from 0 to 1, with higher values for more energetic tracks. The `moods` and `tags` arrays may be empty. Include English and Russian terms where useful. Search ignores case and treats `ё` and `е` alike, without translating words.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/music_library.py" index approved.json -o private/library-01
```

Keep the original audio in place. Reuse `private/library-01/music-library.json` across cuts covered by the same permission. Use a fresh output directory for every command.

## Shortlist candidates

```sh
python3 -B "$S/music_library.py" suggest private/library-01/music-library.json \
  --topic "coast рассвет" --mood calm --energy 0.3 --duration 30 --limit 5 \
  -o private/coast-01
```

Repeat `--mood` for additional preferences. `--duration` filters out tracks shorter than the requested seconds (0 to 86400, default 0). Include any planned start offset in that minimum. `--limit` caps suggestions at 1 to 100 tracks, default 5.

Open `private/coast-01/music-suggestions.json` and review both lists.

- `matches` ranks eligible tracks from 0 to 100. Topic words count across titles, tags and moods. Requested mood words carry more weight and count only in moods. Energy rewards proximity to your target. Check `matched_topic` and `matched_moods` since even a zero score can appear. Listen to candidates under the narration.
- `stale` lists files excluded by path or SHA-256 checks and the reason for each exclusion. If a file moved or changed, verify it again, update the manifest and rebuild in a new directory. If no suitable track remains, keep the cut without music.

## Optional mix

For a 30-second edit, the following example places the musical lift at 12.5 seconds. Substitute the selected file and the actual payoff time. Listen to the preview and check the closing fade before rendering.

```sh
python3 -B "$S/story_mix.py" edit/project.json --bed audio/coast.wav \
  --climax 12.5 --preview --out private/coast-mix-01
```
