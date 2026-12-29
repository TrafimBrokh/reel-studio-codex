# YouTube uploads

Run a local preview with no credentials or network access.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/youtube_publish.py" "edit/export.mp4" --title "Field notes" --privacy private
```

Check the export, title, description, visibility, audience (`--kids yes|no`) and altered media disclosure (`--synthetic yes|no`). Omitted declarations are left to YouTube. Verify the destination channel associated with the token. Never infer permission to upload from an editing request.

For an explicitly authorized upload, provide an unexpired OAuth access token in the environment variable `YOUTUBE_ACCESS_TOKEN` with [youtube.upload scope](https://developers.google.com/youtube/v3/docs/videos/insert). Keep credentials outside the repository and chat. Repeat the reviewed command with `--send`. The entire file and selected metadata go to YouTube. The default visibility is private. Choose unlisted or public explicitly. Subscriber notifications are disabled.

The command uses a [resumable session](https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol) with one streamed PUT. It prints the returned ID, URL and server status. Processing can continue after upload. Verify visibility and processing in YouTube Studio before sharing or retrying. No automatic retries, token refresh or resume across invocations. API quotas and project restrictions apply.
