# Shared media library

Choose a dedicated private folder. The library stores one copy of each unique file and an immutable JSON manifest per collection. A synced folder such as iCloud Drive can replicate it through your existing account. Check folder access first. Writing to a synced folder can trigger uploads immediately. Use a local folder for manual transfers.

```sh
S="$SKILL_DIR/scripts"
L="$PWD/shared library"
python3 -B "$S/media_library.py" --library "$L" add "one/project.json" --name Launch --index shots
python3 -B "$S/media_library.py" --library "$L" add "one/project.json" --name Launch --index shots --copy
python3 -B "$S/media_library.py" --library "$L" add "two/project.json" --name Demo --copy
python3 -B "$S/media_library.py" --library "$L" list --filter Launch
python3 -B "$S/media_library.py" --library "$L" search "coffee"
```

Preview each trusted v2 project before using `--copy`. It includes entire source files, even unused footage and embedded metadata. The manifest contains the chosen name, filename aliases, hashed clip bindings and optional scene data. Keep the original project JSON separately. Only source references are indexed. Paths resolve from the project file.

Supply a matching [scene index](scenes.md) for labels, descriptions, OCR and speech. All indexed moments for the project's source files are included. Rebuild stale indexes before import. With a [CLIP index](semantic.md) as `--index`, run `search "pouring coffee" --semantic` in the Python environment with the local models and dependencies installed. This ranks only compatible embedded scenes. Hits include source times in seconds, asset IDs and snapshot IDs. Check the original shot before cutting.

## Copy out or restore

Set `ASSET` and `SNAP` to full IDs from `list` or `search`. Match the listed extension. Use new destinations on a filesystem supporting hard links. Restoring needs matching clip IDs, kinds and path strings in the supplied project. It writes a new folder containing validated media and a relinked project, preserving the original edits.

```sh
python3 -B "$S/media_library.py" --library "$L" get "$ASSET" --out "new/take.mp4"
python3 -B "$S/media_library.py" --library "$L" relink "one/project.json" --snapshot "$SNAP" --out "Recovered"
```

## Manual Dropbox sync

Use an existing private Dropbox folder and the [Dropbox token setup](dropbox_media.md). Preview with the approval flag omitted. Only add the relevant flag after approval for this destination and content.

```sh
python3 -B "$S/media_library.py" --library "$L" push --dropbox "/Reel Library" --snapshot "$SNAP"
python3 -B "$S/media_library.py" --library "$L" push --dropbox "/Reel Library" --snapshot "$SNAP" --allow-upload
python3 -B "$S/media_library.py" --library "$L" pull --dropbox "/Reel Library" --allow-download
python3 -B "$S/media_library.py" --library "$L" pull --dropbox "/Reel Library" --snapshot "$SNAP" --allow-download
```

On another machine, pull the catalog first, search locally, then pull a selected snapshot to retrieve its media. Catalogs may include sensitive text and vectors. Existing files are verified using [Dropbox content hashes](https://www.dropbox.com/developers/reference/content-hash). Only trust known contributors. Hashes detect corruption and do not authenticate authors. Transfers are additive, without background sync, deletion or automatic conflict resolution. A failed transfer can leave verified files in place. Retry to skip them. Each manifest is limited to 32 MiB. Pull defaults to 2048 MiB total per command, adjustable with `--max-mib`.
