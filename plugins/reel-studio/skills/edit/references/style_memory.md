# Channel style memory

When the user wants style reuse, choose one stable, case-sensitive channel name. Inspect it before planning a new edit. Zero samples means there is no history yet. Learn from accepted [v2 timelines](timeline.md) with their media available, oldest first. Wait for acceptance before learning from a generated draft.

```sh
S="$SKILL_DIR/scripts"
CHANNEL="Studio tips"
python3 -B "$S/style_memory.py" inspect --channel "$CHANNEL"
python3 -B "$S/style_memory.py" learn --channel "$CHANNEL" episode1/project.json episode2/project.json
python3 -B "$S/style_memory.py" history --channel "$CHANNEL"
python3 -B "$S/style_memory.py" apply --channel "$CHANNEL" draft.json -o edits/styled.json
python3 -B "$S/timeline.py" check edits/styled.json
```

Each project contributes one vote per observed field. Medians give shot length in seconds, native title and caption sizes as fractions of the shorter canvas edge, and caption Y as a fraction of height. The most frequent background, text colors, effect and fit win, with recent edits breaking ties. Inspect the result for legibility and cropping. The current brief takes priority.

- Applying writes a fresh copy. It styles the lowest visible picture track and native text, preserving caption Y animation. Hidden tracks and marked brand, karaoke and adjustment overlays are skipped. Explicit native title and caption font settings are learned separately. Rendering needs a matching installed face or falls back to another font. Text baked into footage stays unchanged.
- Use `shotSeconds` for planning. Timing stays intact by default. To trim long shots to that limit and close the gaps before adding sound or titles, run `python3 -B "$S/style_memory.py" apply --channel "$CHANNEL" sequence.json --pace -o cuts.json`. This requires one continuous track from zero with stills, silent or clip-muted videos, and no markers, fades or animation. Short shots keep their length.
- History keeps the latest 50 distinct normalized edits per channel under `~/.local/share/reel-studio/styles`. It stores style measurements, timestamps, fingerprints and the channel name. [Editor profiles](profiles.md) can also store favourite creators and per-project settings. Source paths, words and media stay out of the profile. Use `--library path/to/private/styles` before the command to change that location. The CLI learns only on `learn`. The editor also supports explicit acceptance and optional learning on Save.
- On request, delete this channel's history, creators and automatic settings with `python3 -B "$S/style_memory.py" reset --channel "$CHANNEL" --yes`. Project files stay intact.
