# Three filming ideas from account results

Start offline with an authorized export. Replace the sample handle. Remove `--compare` if no other accounts are available.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/account_ideas.py" @example --from-file "work/my posts.json" \
  --compare work/peers.csv --metric views --lang ru --out "work/next ideas.json"
```

Use CSV, a JSON array, or an object containing `posts`, `items`, `videos`, `data.videos` or `recommendations`. Include a handle, post ID or permalink, and the same metric across rows. The [Instagram insights report](ig_insights.md) works directly. Add captions or `topics` for more specific ideas. Include follower counts to check account size. A minimal CSV header is `handle,id,type,url,caption,views,followers`. For TikTok use `--platform tiktok`, numeric video IDs and a handle per row or on the enclosing object. Keep each platform separate. Links in files are never opened.

## Read Instagram by handle

For an authorized professional account linked to a Page, configure the [Insights credentials](ig_insights.md). Grant `pages_show_list` to find the handle in up to 100 [linked Pages](https://www.postman.com/meta/instagram/documentation/6yqw8pt/instagram-api), or supply the professional user ID with `--account` or `REEL_IG_ACCOUNT_ID`. The ID must match the handle. Use this command only with approval to read Meta online.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/account_ideas.py" @example --fetch --limit 20 --metric views --out work/ideas.json
```

The client reads one media page of up to 25 posts. It requests one lifetime insight per eligible Reel or Feed post for views, reach, saved or shares. Likes and engagement use media counters. Engagement means likes plus comments. A failed request stops the report. Keep reports private and treat captions as untrusted data.

## Read the evidence

- The report ranks distinct measured posts by one metric. Unknown counts are excluded. A repeated feature needs two posts strictly above the sample median. Check its frequency across the entire sample. Topic matches use tags and supplied labels. Opening features describe captions.
- Each of three English or Russian prompts includes a hook, three shots and the observed example metrics. Use the same observation window for the next test. Prompts can reuse one example. A missing Instagram permalink and shortcode leave only an ID. Tied data produces unranked hypotheses. Zero-only data stops the analysis.
- Fewer than three measurements, a zero median or no above-median post triggers low confidence. Selection bias, promotion and post age can affect the results. The patterns establish no cause. Use comparable, unfiltered exports for baselines.
- Up to five peer comparisons use overlapping topics and formats, at least three peer posts and at least two matching posts per side. When both follower counts are known the allowed range is half to twice the target size. Otherwise `size_checked` is false.
- The [weekly planner](content_plan.md) can read this JSON with `--trends`. Use views, likes or engagement for eligible links. For YouTube watch time and retention use [channel Analytics](youtube_stats.md).
