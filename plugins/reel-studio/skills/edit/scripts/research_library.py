"""File aggregate public-post comparisons without retaining captions or raw exports."""
import csv
from datetime import date
import hashlib
from pathlib import Path

import channel_workspace as ws
import creator_library as lib
from competitor_rank import pairs
from rank_outliers import load_posts, canonical_url


def collect(args):
    home, channel = ws.home(args.home)
    source = args.dataset.expanduser()
    topic = lib.clean(args.topic, 300)
    observed = date.fromisoformat(args.observed).isoformat()
    if args.episode:
        folder = ws.episode(home, args.episode)
        if not (folder / "context.json").is_file():
            raise ValueError("Select an existing episode or omit --episode")
    if (source.is_symlink() or not source.is_file() or source.stat().st_size > 8 * 1024 * 1024
            or source.suffix.lower() not in (".csv", ".json")):
        raise ValueError("Use a local CSV or JSON dataset under 8 MiB")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    try:
        rows = load_posts(source)
    except csv.Error as exc:
        raise ValueError("Malformed CSV") from exc
    if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError("Dataset changed during comparison")
    matched, report = pairs(rows, args.metric, 30, 3, args.winners)
    batch = []
    for high, normal in matched:
        user = high["ownerUsername"]
        result = dict(observed=observed, account=user, metric=args.metric,
                      count=high["handle_post_count"], median=high["handle_median"],
                      lowConfidence=high["low_confidence"],
                      note="Same-account comparison. No causal inference or prediction.")
        for label, post in (("standout", high), ("typical", normal)):
            result[label] = dict(row=post["row"], value=post[args.metric],
                                 relativeToMedian=round(post["breakout"], 4),
                                 url=canonical_url(post["url"]))
        batch.append(lib.card("research", topic, lib.encode(result), episode=args.episode,
                              origin="dataset-sha256:" + digest,
                              tags=[args.metric, "comparison", *args.tag]))
    library = home / "marketing/library"
    saved = lib.save(library, channel, batch) if batch else []
    return dict(observed=observed, summary=report, saved=saved)


def register(actions):
    p = actions.add_parser("collect", allow_abbrev=False,
                           help="Save same-account comparisons from one comparable local dataset")
    p.add_argument("--home", required=True, type=Path)
    p.add_argument("--dataset", required=True, type=Path)
    p.add_argument("--observed", required=True, help="Date of the source snapshot, YYYY-MM-DD")
    p.add_argument("--topic", required=True)
    p.add_argument("--episode", default="")
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--metric", choices=("views", "engagement", "likesCount"), default="views")
    p.add_argument("--winners", type=int, choices=range(1, 6), default=1)
    p.set_defaults(handler=collect)
