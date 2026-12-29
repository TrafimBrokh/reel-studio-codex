# Google Drive

Use an existing OAuth access token in the local environment variable `REEL_GOOGLE_DRIVE_TOKEN`. Keep tokens out of prompts, files and command arguments. Prefer [drive.file access](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) for files and folders shared with your OAuth app. The CLI has no sign-in screen or token refresh. It sees only what the app may access.

~~~sh
S="$SKILL_DIR/scripts"
python3 -B "$S/gdrive.py" list --folder root
python3 -B "$S/gdrive.py" import "$FILE_ID" --out "work/interview.mov"
python3 -B "$S/gdrive.py" upload "work/final/export.mp4" --folder "$FOLDER_ID"
~~~

The first command lists a single folder page. Use `--page` with the returned `nextPageToken` to continue. Use the Drive IDs from that listing. Import a user-authorized media file with the matching extension to a new name. The default limit is 2048 MiB, adjustable with `--max-mib`. The import checks the media with ffprobe. Google-native documents and shortcut resolution are unsupported.

Upload previews run locally. Only add `--allow-upload` after the user authorizes the exact video and destination. The entire export, including metadata, is sent. Check the folder's sharing settings. Each submission creates a separate file even when the name already exists. The CLI uses the [resumable upload protocol](https://developers.google.com/workspace/drive/api/guides/manage-uploads) in one pass. Check Drive before retrying an interrupted upload. Redirects are rejected.
