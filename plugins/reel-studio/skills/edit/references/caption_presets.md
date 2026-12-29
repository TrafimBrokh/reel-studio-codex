# Caption style library

Use a project-local library to keep styles consistent across videos. Five built-ins are available — `mint`, `amber`, `poster`, `ice` and `solo`.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/caption_presets.py" list
python3 -B "$S/caption_presets.py" save sunrise --base amber --highlight '#FF7744' --group 3
python3 -B "$S/caption_presets.py" apply sunrise clip-a/project.json clip-b/project.json --out styled
python3 -B "$S/timeline.py" check styled/001/project.json
```

- Save an existing [karaoke](karaoke.md) design with `save my-style --style highlighted/style.json`. Inspect it with `show my-style`. Edit `caption-styles/my-style.json` to change it, or save a new name. To share a library between folders put `--library path/to/styles` before the subcommand. Pass its JSON files directly to `karaoke.py --style`.
- `apply` creates numbered folders in argument order, each containing a new `project.json` and `style.json`. The batch is published locally only if every project succeeds. Originals stay intact.
- Native subtitle clips need `"caption": true`. They take the color, relative font size, vertical position and optional uppercase transformation. Existing text, phrase timing and other titles stay unchanged unless you request uppercase. Use `--track 2` to style only the third native caption track.
- Karaoke projects need their output-timed `words.json` next to `project.json`. The tool redraws the overlay track from those words using the full style, including highlight color, stroke, group size and optional `--font`. Make timing changes in the words file before restyling. Keep native captions and karaoke in separate projects for this operation.
