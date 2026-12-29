# Review a TikTok direct post

Direct Post requires a configured TikTok app with `video.publish` granted by the creator. Provide the authorized user access token only via `REEL_TIKTOK_TOKEN`, privately. The project includes no client credentials, OAuth login or app approval. TikTok restricts unaudited clients to private accounts and `SELF_ONLY` visibility. Public visibility needs an audited app and permission from the creator. Review [TikTok's integration guidelines](https://developers.tiktok.com/docs/en/content-sharing-guidelines) and [Direct Post API](https://developers.tiktok.com/docs/en/content-posting-api-reference-direct-post). A private uploader for an internal team is not an eligible use of Direct Post. The [inbox workflow](tiktok.md) lets a creator finish the edit inside TikTok.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tiktok_publish.py" "exports/take 1/export.mp4" --title "Snow day"
```

This is an offline plan. To enable the review form for a specifically authorized post, add `--confirm-publish USERNAME` using the expected TikTok handle without the @ sign. Open the printed local URL on the same Mac. Keep the URL private. Each page loads the current creator settings and checks the account and duration. Use a file the browser can play, ideally H.264 MP4.

The creator must watch the preview, review the account and caption, explicitly select the audience, check any desired interactions and make the required commercial or AI disclosures. Leave the final agreement and **Post to TikTok** action to the creator. The form links to TikTok's music confirmation and branded content policy. No video is sent until the user consents and submits. Each session accepts one upload.

Keep the terminal running until the result appears. Processing may take several minutes. Only `PUBLISH_COMPLETE` confirms publication. Use `python3 -B "$S/tiktok.py" status PUBLISH_ID` to check later. If interrupted, check the existing job and the account before any retry. Stop the local review server with Ctrl+C when finished.
