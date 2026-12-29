"""Read watch time and a retention curve for one video on the authorized channel."""
from datetime import date
import math
from urllib.parse import urlencode

import youtube_api as yt


WATCH = ("views", "estimatedMinutesWatched", "averageViewDuration", "averageViewPercentage")
POSITION = "elapsedVideoTimeRatio"
CURVE = ("audienceWatchRatio", "relativeRetentionPerformance")


def date_range(start, end):
    try:
        dates = date.fromisoformat(start), date.fromisoformat(end)
        if tuple(d.isoformat() for d in dates) != (start, end) or dates[0] > dates[1]:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Use --analytics with --start and --end in YYYY-MM-DD order") from None
    return {"startDate": start, "endDate": end}


def query(params, metrics, dimension=None):
    """Match columns by name. Preserve unavailable metrics, zeroes and replay ratios above 1."""
    params = dict(params, metrics=",".join(metrics))
    if dimension:
        params["dimensions"] = dimension
    payload = yt.request("GET", "https://youtubeanalytics.googleapis.com/v2/reports?" + urlencode(params))
    headers = payload.get("columnHeaders")
    rows = payload.get("rows", [])
    if not isinstance(headers, list) or not isinstance(rows, list) or "error" in payload:
        raise ValueError("Invalid YouTube Analytics response")
    names = [h.get("name") for h in headers if isinstance(h, dict)]
    expected = (*metrics, dimension) if dimension else metrics
    if len(names) != len(headers) or len(names) != len(expected) or not all(k in names for k in expected):
        raise ValueError("Unexpected YouTube Analytics columns")
    results = []
    for row in rows:
        if not isinstance(row, list) or len(row) != len(names):
            raise ValueError("Invalid YouTube Analytics row")
        for value in row:
            if value is not None and (type(value) not in (int, float) or not 0 <= value < 1e24
                                      or not math.isfinite(value)):
                raise ValueError("Invalid YouTube Analytics number")
        results.append(dict(zip(names, row)))
    return results


def read_video(video, period):
    params = dict(period, ids="channel==MINE", filters="video==" + yt.video_id(video))
    summary = query(params, WATCH)
    if len(summary) > 1:
        raise ValueError("Expected one aggregate per video")
    curve = query(params, CURVE, POSITION)
    positions = [item[POSITION] for item in curve]
    if any(t is None or t > 1 for t in positions) or len(set(positions)) != len(positions):
        raise ValueError("Invalid YouTube retention position")
    totals = summary[0] if summary else dict.fromkeys(WATCH)
    totals["retention"] = sorted(curve, key=lambda row: row[POSITION])
    return totals
