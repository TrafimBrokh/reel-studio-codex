# Local timeline history

Save the current timeline in the editor first. Run from the project directory with a trusted project.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/versions.py" save project.json --name "Before the new intro"
python3 -B "$S/versions.py" list project.json
python3 -B "$S/versions.py" restore project.json "$VERSION_ID" --out "Recovered edit.json"
```

Set `VERSION_ID` to an ID from the list. Names can repeat. The list shows the latest snapshots first, with UTC timestamps and clip counts. The optional `--out` creates a new file and adjusts relative media paths. Omit it to restore in place after closing the editor. An in-place restore saves the current valid project as **Before restore** if its contents change. If the current JSON is damaged, use `--out`.

Keep `.reel-studio/<project filename>/versions/` beside the project. Each snapshot stores just the timeline and metadata. Source media, imports and externally edited files need their own backups. Snapshots persist across restarts without automatic pruning. Renaming or moving the project requires moving the associated history folder too. Keep this data private.
