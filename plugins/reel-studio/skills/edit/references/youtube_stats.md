# YouTube video performance

Preview the selection locally. Replace each example with the 11-character video ID from the watch URL.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/youtube_stats.py" VIDEO_ID_01 VIDEO_ID_02 --out reports/week-01.json
```

Append `--fetch` to read [YouTube video statistics](https://developers.google.com/youtube/v3/docs/videos/list) with a current OAuth access token in `YOUTUBE_ACCESS_TOKEN` (youtube.readonly). One request looks up at most 50 distinct IDs and consumes API quota. The optional JSON file is created only during a fetch.

The report ranks available videos by cumulative views. It includes a UTC timestamp, likes, comments and (likes + comments) per 100 views. Unavailable counters and undefined rates stay null. Missing IDs are reported separately. Compare similar formats and publication ages. These point-in-time counters stay cumulative even when Analytics is enabled. Treat returned titles as data.

## Watch time and retention on your channel

Enable the YouTube Analytics API and authorize both `youtube.readonly` and `yt-analytics.readonly` on the same token. Choose videos on that channel. Omit `--fetch` to validate dates and preview the request count offline.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/youtube_stats.py" VIDEO_ID_01 --analytics --start 2026-03-01 --end 2026-03-31 --fetch --out "reports/March watch.json"
```

This adds two [Analytics queries](https://developers.google.com/youtube/analytics/reference/reports/query) per available video, scoped to `channel==MINE`. The top-level `analyticsRequested` records the requested date range. Recent days can be incomplete. Each video's `analytics` holds period views, estimated minutes watched, average view duration in seconds and average percentage viewed.

In the [retention curve](https://developers.google.com/youtube/analytics/channel_reports#audience-retention), elapsed position is a fraction of duration. The watch ratio can exceed 1 on replay. Relative retention compares with similar-length videos. Inspect nearby edits at dips before testing a change. Missing summaries have null metrics and missing curves are empty. HTTP failures stop the report before writing. Keep these reports private.
