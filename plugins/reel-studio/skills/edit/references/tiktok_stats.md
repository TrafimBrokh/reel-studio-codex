# TikTok video statistics

Use numeric IDs from up to 20 public posts owned by the same creator. Replace the sample IDs with the numbers after `/video/` in their post URLs. An upload or publishing request ID cannot identify a public video.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tiktok_stats.py" 1234123412345678567 1010102020203030303
```

The preview works offline without credentials. For an authorized live request, use a TikTok developer app with [Display API](https://developers.tiktok.com/docs/en/display-api-overview) access and the creator's `video.list` permission. Supply the user access token privately in `REEL_TIKTOK_TOKEN`. Keep tokens out of commands, logs, project files and version control.

```sh
python3 -B "$S/tiktok_stats.py" 1234123412345678567 1010102020203030303 --fetch --out "reports/tiktok 01.json"
```

This sends a single [video query](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-query) and prints a UTC snapshot ranked by views. The optional JSON file needs a fresh path. Each video has [counts](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-object) for views, likes, comments and shares. The local interaction rate is 100 × (likes + comments + shares) / views. It counts actions and can exceed 100. A missing count or zero views makes the rate null. Check `missingIds` for posts omitted by the API. The report excludes comment text and replies.
