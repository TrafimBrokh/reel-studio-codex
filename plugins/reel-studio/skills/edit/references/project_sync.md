# Continue a project on another Mac

Choose a private folder already mirrored on both Macs, for example by iCloud
Drive or Dropbox. Supply the actual local directory on each Mac. The app writes
only to its `ReelStudio-v1` subfolder and keeps each working copy separately.

```sh
S="$SKILL_DIR/scripts"
export REEL_STUDIO_SYNC_DIR="$HOME/Dropbox/Reel projects"
python3 -B "$S/studio.py" "Cut one.json" --open
```

Save the edit. In **Инструменты → Проект → Синхронизация проекта**, enter
`summer-01`, choose **Обновить**, then **Отправить**. Wait for the folder
provider to finish. On the second Mac open a new empty project, select
`summer-01` and choose **Получить версию**. The editor saves the received
timeline locally and keeps the previous edit in version history. With the
checkbox enabled, each save in that tab updates the shared folder and a check
every 45 seconds in the foreground reports incoming changes. Re-enable the
checkbox when reopening the editor. Receiving changes always takes a click.

The same workflow is available in Terminal. Set both variables above on each
Mac. The second Mac needs only an existing parent directory for its new JSON.

```sh
# First Mac
python3 -B "$S/project_sync.py" push "Cut one.json" summer-01
# Second Mac
python3 -B "$S/project_sync.py" list
python3 -B "$S/project_sync.py" pull "My copy.json" summer-01
python3 -B "$S/studio.py" "My copy.json" --open
# After editing and closing Studio
python3 -B "$S/project_sync.py" push "My copy.json" summer-01
python3 -B "$S/project_sync.py" status "My copy.json" summer-01
```

Concurrent offline edits remain separate. Use **Обновить** to inspect versions
marked with a dot. To resolve a conflict or roll back, receive the desired
version and then send it. The CLI equivalent is `pull "My copy.json" summer-01
--revision FULL_ID --replace`, followed by `push`. Copy the full ID from
`status`. Prior revisions are retained. The app does not merge clip edits.

- Media must be inside the project directory without symlinks. For a separate
  source tree, explicitly set `REEL_STUDIO_SYNC_MEDIA_DIR` to its absolute path.
- Review the project before sending. The share contains unencrypted v2 metadata,
  versions, full referenced media, generated clips, reversible audio and speed
  sources, and the project's import list including unused imports. Custom fields
  travel unchanged. Only use a trusted shared folder. Hashes check integrity.
- Paired reference videos must be registered clips or imports. Links stay
  bookmarks. Sync copies approved grade originals, settings and associated LUTs.
  A missing or unsafe recipe leaves the rendered video intact with a warning.
- Installed fonts stay local. To share privately uploaded karaoke fonts, set
  `export REEL_STUDIO_SYNC_FONTS=1` before launching on **both** Macs, only
  where the licence permits it. Otherwise the rendered titles transfer and a
  warning explains that editing needs the font. No fonts are installed system-wide.
- Exports, caches and unsupported effect recipes stay local. Revision files and
  deduplicated media remain until the user removes the shared copy.
- Check provider quota and availability. A local write does not confirm delivery
  to the other Mac. Wait for missing files to arrive and retry an interrupted sync.
  The editor limits each JSON to 16 MiB. Keep an independent backup.
