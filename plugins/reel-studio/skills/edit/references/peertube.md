# Short videos on PeerTube

Open **Проект → Лента трендов и идей**. Choose [TILvids](https://tilvids.com/about/instance) or [Framatube](https://framatube.org/about/instance) and press **Загрузить без ключа**. The optional checkbox refreshes an expired list on opening this tool in the current tab. Switching servers disables automatic reads. The six-hour cache lives in the running editor. Duration and niche filters work locally.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/tool_peertube.py" --source tilvids.com --seconds 90
python3 -B "$S/tool_peertube.py" --source framatube.org --seconds 180 --niche tech --execute
```

The first command previews offline. The second performs one public [PeerTube API](https://docs.joinpeertube.org/api-rest-reference/api/video.html) GET for up to 100 entries in the server's trending order. The CLI has no cache. No API key, account or media download is involved.

Results preserve server order and source position before local filters. They include public videos with a listed licence, duration of 1–60, 90 or 180 seconds depending on your selection, and a view count. Live streams and items marked sensitive are excluded. The [niche](trends.md) matches words in the title or category. Select all topics if a narrow filter returns no matches.

The list reflects the chosen server's view of PeerTube and may include federated entries and landscape videos. Counts are server-reported totals. The listing cannot establish popularity on Instagram or TikTok. Follow the source link to check attribution and licence details before considering reuse. This tool provides metadata and links only.
