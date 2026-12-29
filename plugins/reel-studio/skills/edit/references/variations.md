# Compare alternate openings and endings

Save the base edit. Run this in the project directory to generate four independent, editable timelines. The command combines each opening title with each ending. Omit either option to vary only the other. Titles default to two seconds and shrink to avoid overlapping each other on a short timeline.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/variations.py" project.json --out tests-01 \
  --hook "What changed?" --hook "Watch the second step" \
  --ending "Try it today" --ending "Save this for later"
python3 -B "$S/studio.py" tests-01/01.json --open
```

For alternate shots or a control version, save an array like this as `ideas.json`. Replace the media names and text clip IDs with ones from your project.

```json
[
  {"name":"Control"},
  {"name":"Product first","intro":"demo.mov","replace":{"title-1":"Three steps"}},
  {"name":"Short close","remove":["title-1"],"outro":"end card.png","ending":"Your turn"}
]
```

```sh
python3 -B "$S/variations.py" project.json --spec ideas.json --seconds 1.5 --out tests-02
```

- Paths for `intro` and `outro` are relative to the original project. Videos play in full, including audio. Stills and title overlays use `--seconds`. The intro shifts the original clips together.
- `remove` drops clips by ID without closing gaps. `replace` changes the content of existing text clips in place. `hook` and `ending` add new titles. Check for clashes with existing graphics.
- Open the numbered JSON files individually or submit them to [render jobs](jobs.md). The initial `manifest.json` lists names, filenames and durations. Revisions are independent and reference the original media, including hidden imports. Keep the sources in place.
