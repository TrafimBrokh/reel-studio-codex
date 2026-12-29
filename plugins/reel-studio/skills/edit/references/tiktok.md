# Send a draft to TikTok

Use [Upload a Video as a Draft](https://developers.tiktok.com/docs/en/content-posting-api-reference-upload-video) to send an approved local export to the creator's TikTok inbox. The creator finishes the edit and decides whether to post in TikTok. Use a configured TikTok app with Content Posting API access and an authorized user token with `video.upload` and `user.info.basic`. Provide it only in `REEL_TIKTOK_TOKEN`. Keep it out of chat, command arguments and source control.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tiktok.py" draft "exports/take 1/export.mp4"
```

This preview checks the local file offline. Watch the entire export, including the audio. The live transfer sends the entire selected file to TikTok including metadata. Only use original content you have permission to share.

To verify the receiving account online, run `python3 -B "$S/tiktok.py" profile`. After explicit authorization for the file and account, repeat the draft command with `--confirm-upload OPEN_ID` using the open ID shown for that account. The profile is checked again before transfer.

Track progress with `python3 -B "$S/tiktok.py" status PUBLISH_ID` using the ID printed during initialization. `SEND_TO_USER_INBOX` indicates a draft. Only `PUBLISH_COMPLETE` indicates publication. Check status and the inbox before retrying an interrupted upload. Processing times and account quotas apply. Transfers require the official HTTPS upload host `open-upload.tiktokapis.com`. The client refuses other hosts. See [TikTok transfer rules](https://developers.tiktok.com/docs/en/content-posting-api-media-transfer-guide).
