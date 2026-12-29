# Instagram performance report

Read lifetime insights for up to 25 selected professional Feed posts or Reels. Use a professional account linked to a Facebook Page, a supported Graph version in `REEL_META_VERSION` and an authorized Facebook **User** token in `REEL_IG_USER_TOKEN`. Keep access tokens out of commands, source files and reports. The publishing Page token is separate.

Meta requires `instagram_basic`, `instagram_manage_insights` and `pages_read_engagement`. Additional access can apply to business-managed accounts. Check the [media insights reference](https://developers.facebook.com/docs/instagram-platform/instagram-graph-api/reference/ig-media/insights/) for current eligibility and metric availability.

Use published media IDs, including the `media_id` returned by [Reel publishing](instagram.md). The following example reads Meta online. Keep the report private.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/ig_insights.py" "$REEL_ID" "$POST_ID" -o work/performance.json
python3 -B "$S/rank_outliers.py" work/performance.json --metric views --out work/ranking.json
```

The report records views, reach, likes, comments, saves, shares, total interactions and average watch time for Reels in Meta's native units. Missing metrics are listed and represented as `null`. Interactions per 100 reached uses total interactions divided by reach, multiplied by 100. It can exceed 100. Reach is an estimate. These figures do not represent total paid campaign results. Compare posts of similar age. A rejected request stops the report before writing the file.
