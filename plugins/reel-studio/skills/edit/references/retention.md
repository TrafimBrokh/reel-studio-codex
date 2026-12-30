# Observed audience retention

Use one authorized export for the exact published edit. Supply its duration in seconds or the director report from the same cut. A different trim, title sequence or playback speed changes the mapping. This tool runs entirely offline.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/retention.py" audience.csv --duration 28.5 --out "reports/observed.json"
python3 -B "$S/film_director.py" published.mp4 --out "reports/film.json"
python3 -B "$S/retention.py" audience.csv --director "reports/film.json" --out "reports/aligned.json"
```

## Input

Export one position column and one audience column. The simplest CSV header is `seconds,retention_percent`. Other columns are ignored. Use UTF-8 and a comma, semicolon or tab separator. Decimal commas work with a semicolon, tab or quoted CSV field.

| Position header | Values |
|---|---|
| `seconds`, `time`, `Время (с)` | Seconds or a clock such as `1:04.5` |
| `time_percent`, `Time (%)`, `Время (%)` | Elapsed percentage from 0 to 100 |
| `elapsedVideoTimeRatio`, `time_ratio` | Elapsed fraction from 0 to 1 |

Use `retention_percent`, `retention`, `Audience retention (%)` or `Удержание аудитории (%)` for percentages. A bare 0.8 in these fields means 0.8%. Use `audienceWatchRatio` or `retention_ratio` for fractions where 0.8 means 80%. Percent columns accept an optional % suffix. Replays can push values above 100%.

Alternatively select one video from a previously saved [YouTube Analytics report](youtube_stats.md) with its actual ID. This reads the watch ratio and elapsed fraction, ignoring relative performance.

```sh
python3 -B "$S/retention.py" "reports/March watch.json" --video-id VIDEO_ID_01 \
  --director "reports/film.json" --out "reports/channel.json"
```

Keep each input below 2 MiB and supply 2–10,000 distinct points. Missing or duplicate measurements and invalid units stop the import. Keep exports private. Omit `--out` for JSON on stdout or choose a fresh filename.

## Interpretation

- `points` preserves sampled percentages in chronological order. Compare `coverageStart` and `coverageEnd` with the edit. The first and last observed points may fall inside the video.
- `drops` ranks up to ten decreases between adjacent measurements. Each `delta` is the positive loss in percentage points. Check the entire time window, especially when sampling intervals vary. `peaks` lists up to ten interior local maxima. A flat peak uses its first measurement.
- `segmentIndexes` contains zero-based indices into the supplied director report. Drops overlap the interval from one measurement to the next. Peaks belong to the segment starting at or before their time and ending after it. The last segment includes the final frame. A segment with no observations has only boundaries, index and a zero count.
- The report never substitutes an attention estimate for a missing observation. Wide gaps and limited coverage generate warnings. The curve alone cannot establish why people left or replayed a section. Review the matching edits before changing a new cut.
