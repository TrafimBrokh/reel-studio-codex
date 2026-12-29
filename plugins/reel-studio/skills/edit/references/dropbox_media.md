# Dropbox

Supply an existing OAuth access token in the local environment variable `REEL_DROPBOX_TOKEN`. Keep it out of prompts and files. Use the [minimum Dropbox scopes](https://developers.dropbox.com/oauth-guide) for the action. Listing uses `files.metadata.read`, importing uses `files.content.read`, and uploading uses `files.content.write`. Prefer an app folder when it contains the files you need.

~~~sh
S="$SKILL_DIR/scripts"
python3 -B "$S/dropbox_media.py" list --folder "/Clips"
python3 -B "$S/dropbox_media.py" import "/Clips/Take 1.mov" --out "work/take-1.mov"
python3 -B "$S/dropbox_media.py" upload "work/final/export.mp4" --to "/Exports/Reel 1.mp4"
~~~

The paths start at the account or app folder root. Use `list --cursor "$CURSOR"` for the next page when a cursor is returned. Import a user-authorized media file by its Dropbox path. Use the matching file extension at a fresh destination. The import checks the media with ffprobe. The default limit is 2048 MiB. Adjust with `--max-mib` as needed.

The upload example only previews. Add `--allow-upload` when the user has authorized the video and the exact destination. Check who can access that folder. The entire video including metadata is sent. Existing files are never replaced. Large exports use [sequential upload sessions](https://www.dropbox.com/developers/documentation/http/documentation#files-upload_session-start). There is no automatic token refresh or resume after interruption. Check the destination before retrying.
