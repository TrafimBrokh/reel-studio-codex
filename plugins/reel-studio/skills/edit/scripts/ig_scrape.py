"""Preview or submit one explicitly budgeted public Instagram metadata query.

Adapted from Aiden Johnston's Reel Studio (MIT). Dry run unless --execute is set.
"""
import argparse
import http.client
import json
import os
import re
from pathlib import Path
from urllib.parse import urlencode


FIELDS = ("ownerUsername", "url", "type", "timestamp", "shortCode",
          "likesCount", "commentsCount", "videoViewCount", "caption")
ENDPOINT = "/v2/actors/apify~instagram-post-scraper/run-sync-get-dataset-items"


def read_handles(path):
    """Read handles from a small explicit list. Never interpret links or markup."""
    if not path.is_file() or path.stat().st_size > 64 * 1024:
        raise ValueError("Supply a local handle list up to 64 KiB.")
    names = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(re.sub(r"^[-*+]\s+", "", line))
    return usernames(names)


def usernames(names):
    if (not names or len(names) > 50
            or any(not re.fullmatch(r"@?[A-Za-z0-9._]{1,30}", h) for h in names)):
        raise ValueError("Supply 1–50 public Instagram usernames.")
    return list(dict.fromkeys(h.lstrip("@").lower() for h in names))


def _metadata(row, image_links):
    result = {field: row.get(field) for field in FIELDS}
    if image_links:
        # Keep only complete, validated static sequences. Nested child objects
        # can include unrelated identities and signed video URLs.
        from competitor_images import image_urls
        try:
            urls = image_urls(row)
        except ValueError:
            return result
        if row["type"].lower() in ("sidecar", "carousel"):
            result["images"] = urls
        else:
            result["displayUrl"] = urls[0]
    return result


def run_once(token, data, budget, *, image_links=False):
    fields = FIELDS
    if image_links:
        fields += ("displayUrl", "images", "childPosts", "videoDuration", "productType", "isVideo")
    query = urlencode({"fields": ",".join(fields), "maxTotalChargeUsd": budget,
                       "timeout": 270, "restartOnError": "false"})
    connection = http.client.HTTPSConnection("api.apify.com", timeout=310)
    try:
        connection.request("POST", f"{ENDPOINT}?{query}", body=json.dumps(data).encode(),
                           headers={"Content-Type": "application/json",
                                    "Authorization": "Bearer " + token})
        response = connection.getresponse()
        if response.status != 200 and response.status != 201:
            raise SystemExit(f"Apify HTTP {response.status}. Check the run in Apify before considering a retry.")
        rows = json.load(response)
    except (http.client.HTTPException, OSError, ValueError):
        raise SystemExit("Apify run status uncertain. Check the console before considering a retry.")
    finally:
        connection.close()
    if not isinstance(rows, list):
        raise SystemExit("Unexpected response. Check the Apify run.")
    return [_metadata(row, image_links)
            for row in rows if isinstance(row, dict) and row.get("ownerUsername")]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("handles", nargs="*", help="Public usernames, with or without @")
    parser.add_argument("--handles-file", type=Path, help="Local list with one username per line")
    parser.add_argument("--image-links", action="store_true", help="Keep private static CDN links for later review")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--out", type=Path, default=Path("marketing/research/dataset.json"))
    parser.add_argument("--execute", action="store_true", help="Submit one potentially billable run")
    parser.add_argument("--max-usd", help="User-authorized spending limit in US dollars")
    args = parser.parse_args()
    if args.handles and args.handles_file:
        parser.error("Choose usernames or --handles-file.")
    try:
        handles = read_handles(args.handles_file) if args.handles_file else usernames(args.handles)
    except (OSError, ValueError):
        parser.error("Supply 1–50 usernames or a local UTF-8 list with one username per line.")
    if not (1 <= args.days <= 365 and 1 <= args.limit <= 200):
        parser.error("Use 1–365 days and a limit of 1–200.")
    if args.image_links:
        print("Includes eligible static image links in the private dataset. No media downloaded.")
    payload = {"username": handles, "resultsLimit": args.limit,
               "onlyPostsNewerThan": f"{args.days} days", "skipPinnedPosts": True}
    if not args.execute:
        print("Preview only. No request sent.")
        print(json.dumps(payload, indent=2))
        return
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,4})?", args.max_usd or "") or float(args.max_usd) <= 0:
        parser.error("--execute requires a positive --max-usd amount approved by the user.")
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        parser.error("Set APIFY_TOKEN in the environment.")
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        # Reserve a fresh output before billing. A failed request leaves an empty
        # marker to discourage blindly resubmitting an indeterminate run.
        with open(args.out, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as file:
            rows = run_once(token, payload, args.max_usd, image_links=args.image_links)
            if not rows:
                raise SystemExit("No usable posts. Check the Apify run.")
            json.dump(rows, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except FileExistsError:
        parser.error("Output already exists. No new request sent.")
    except OSError:
        parser.error("File error. Check the output path and Apify console before retrying.")
    print(args.out.resolve())


if __name__ == "__main__":
    main()
