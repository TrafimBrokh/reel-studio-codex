# Editable title styles

A v2 text clip may include a local font family, weight, outline and shadow. The style survives project validation and is drawn during export. Existing text clips keep their default look.

```json
{"kind":"text","id":"heading","text":"Hello","at":0,"duration":2,"track":1,"fontSize":64,
 "titleStyle":{"family":"Georgia","bold":true,"outline":0.04,"shadow":0.08}}
```

Save the clip in the project's `clips` array and check the result locally.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/timeline.py" check edit.json
python3 -B "$S/timeline.py" render edit.json --out work/titles
```

Outline width and downwards shadow offset are fractions of font size from 0 to 0.25. Both use dark ink. The renderer looks up upright TTF and OTF faces in standard user font folders and a subset of system fonts. It caches the list until restart. Check that the selected face covers your alphabet. Fonts stay on the device. Missing families fall back to Arial or DejaVu Sans. Browser and export metrics may vary.
