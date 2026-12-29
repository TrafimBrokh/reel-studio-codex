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


def run_once(token, data, budget):
    query = urlencode({"fields": ",".join(FIELDS), "maxTotalChargeUsd": budget,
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
    return [{field: row.get(field) for field in FIELDS}
            for row in rows if isinstance(row, dict) and row.get("ownerUsername")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("handles", nargs="+", help="Public usernames, with or without @")
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--out", type=Path, default=Path("marketing/research/dataset.json"))
    parser.add_argument("--execute", action="store_true", help="Submit one potentially billable run")
    parser.add_argument("--max-usd", help="User-authorized spending limit in US dollars")
    args = parser.parse_args()
    if any(not re.fullmatch(r"@?[A-Za-z0-9._]{1,30}", h) for h in args.handles):
        parser.error("Supply usernames only.")
    if min(args.days, args.limit) <= 0:
        parser.error("Use positive days and limit.")
    handles = list(dict.fromkeys(h.lstrip("@").lower() for h in args.handles))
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
        with args.out.open("x", encoding="utf-8") as file:
            rows = run_once(token, payload, args.max_usd)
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
