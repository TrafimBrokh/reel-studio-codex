# Compare alternate edits

## Generate up to 20 cuts from one timeline

Use a saved v2 project with a visible image or video track. Choose a new directory and a count from 1 to 20. No list of ideas or extra media is required.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/variations.py" "Source edit.json" --auto 20 --seed 13 --out "alternate edits"
python3 -B "$S/studio.py" "alternate edits/02.json" --open
```

The same seed repeats the choices. Each set of five tries a gradual build, the last section first, alternating highlights, a teaser and the opening plus closing sections. The generator varies playback speed, canvas ratio and the colour effect on the lowest visible picture track. Existing blur stays in place. Each project is editable and `manifest.json` lists its filename, edit description and duration.

Cuts follow clip starts on that track. A single long shot uses evenly spaced sections. The generator groups long sequences into at most 16 sections and moves cuts past caption cues. Picture, voice, soundtrack, text, keyframes and markers follow the selected intervals together on the project frame grid. Playback stays at the original rate for a section when retiming would erase a clip or exceed speed limits.

Review speech order, sound cuts, framing, masks and text before rendering. Section selection uses timing alone and can interrupt speech without captions or a continuous soundtrack. Very short or fully captioned takes may allow only framing, colour and speed changes. External subtitle files stay untouched. Export the chosen project to generate a matching SRT from caption clips.

## Compare alternate openings and endings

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
