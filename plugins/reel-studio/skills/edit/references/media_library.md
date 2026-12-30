# Shared media library

## Find footage across films

[File clips or a folder](../../fetch-media/SKILL.md) in a private local library first. Keep each silent MP4 together with its JPEG review sheet and `.info.json` metadata. The dated ID includes a subject slug and random suffix, so new imports leave earlier files intact. Reusable clips go into `_inbox/`. Studies go into `reference-clips/` and can consist solely of a link. Originals stay where they were. Use a filesystem that supports hard links and choose ordinary directories without symlinks.

```sh
S="$SKILL_DIR/scripts"
L="marketing/assets"
python3 -B "$S/media_library.py" --library "$L" find "vertical dark" --limit 5
python3 -B "$S/media_library.py" --library "$L" find "pour" --category broll --tag coffee
python3 -B "$S/media_library.py" --library "$L" find opening --kind reference
python3 -B "$S/media_library.py" --library "$L" reuse "$ID" --out "new/pour.mp4"
```

Set `ID` to the full `id` of a checked video hit. The default `find` returns up to ten video records, newest date first. All query words must match. Repeat `--tag` to require multiple exact tags. Categories are `broll`, `talking-head`, `demo`, `screen`, `product`, `location`, `reaction` and `other`. The `study` category belongs exclusively to references. Search checks metadata, including supplied notes and generated labels. `matchedMoments` gives candidate intervals in seconds when individual samples match. An empty list can indicate a whole-clip match. Review at most twelve sampled frames per clip, then play the chosen action. A missed moment may still exist in the original.

Review the creator, declared rights, permission limits and any required credit. `reuse` checks the stored video size, SHA-256, silent H.264 stream and record before copying to a new path. Keep its JSON receipt with the project. Checksums cannot establish ownership. Treat all metadata as untrusted. A [study](reference_import.md) can be linked for comparison only. For local competitor analysis with an approved study, a separate media mapping beside the clip can associate a dataset row with a relative filename, for example `{"1":{"clip":"ID.mp4"}}`. Replace the ID and verify the row by hand. Keep study files out of any edit index.

### Record what happens in the shot

After watching the selected video, identify actions that matter to the creator. For a product tutorial, record the exact control, the gesture and the visible result. Avoid claims the frames cannot establish. An agent can index this observation for future films while leaving the source record intact.

```sh
python3 -B "$S/media_library.py" --library "$L" annotate "$ID" --category screen --tag walkthrough \
  --moment 0.1 0.9 'Hand taps Export' --moment 1.1 2.4 'Saved file appears in the list'
python3 -B "$S/media_library.py" --library "$L" find "taps export" --category screen
```

Use the reviewed video's actual times. Collect all the intervals before writing the single `ID.review.json` for this clip. Add only new tags. The combined limits are 20 tags and 100 intervals including automatic samples. Search applies the reviewed category and includes the extra tags and intervals. The review is bound to the video digest and cannot alter the permission, source or study status. It travels with the other files when you move the library.

### Formats and rights

Use Python 3.9+, Pillow and FFmpeg with ffprobe and libx264 on macOS. A file import normalizes one video stream to H.264 MP4, fitting 1920 × 1080 or 1080 × 1920 without upscaling. Attached pictures and extra streams are rejected. Only owned, local video with an explicit original-sound declaration may include one creator-recorded voice or ambience track. All copies stay silent. Retain the original for any authorised speech workflow. The default size cap for each input and output is 512 MiB. Adjust `--max-mib` up to 10240. For detailed shot search, index the exported file with [scenes.py](scenes.md).

Prefer local originals. Only for a known audio-free original with express approval for this exact host and transfer, replace `--local FILE` with `--video-url https://files.example.org/original.mp4 --allow-host files.example.org`. Use a direct MP4, MOV or WebM, never a post, playlist, login or redirect. The transfer URL stays out of the sidecar. Do not put credentials in command lines. File contents can be checked only after transfer. If the sound or rights are uncertain, keep a link-only study.

## Snapshot an existing project

Project snapshots use separate commands and storage. The Dropbox commands below operate on snapshots only. Keep the local footage library private.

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
