# Signed render notifications

Use this optional entry point when the user has authorized job notifications to one trusted HTTPS receiver. For local-only jobs, use the standard [render API](render_api.md) without notifications.

Set `REEL_API_TOKEN` as described in the API guide. Configure `REEL_WEBHOOK_SECRET` on this Mac and on the receiver through a secure secret store. Use a separate random secret of 32–128 URL-safe letters, digits, underscores or hyphens. Keep credentials out of the endpoint URL, shell history, chat and Git. Set `REEL_WEBHOOK_URL` to the approved HTTPS endpoint, without credentials, query or fragment.

```sh
S="$SKILL_DIR/scripts"
: "${REEL_API_TOKEN:?Configure API access}" "${REEL_WEBHOOK_SECRET:?Configure signing}"
: "${REEL_WEBHOOK_URL:?Configure the approved endpoint}"
python3 -B "$S/hooks.py" --project intro=edit/project.json --out renders/events-01
```

Submit jobs as in the API guide. One POST is attempted after each completed or failed render. The JSON body contains `event` (`render.done` or `render.error`), the job `id` and `format`. The renderer never includes the project name, file paths, errors, media, transcript, credentials or result URL. A receiver can use the job ID with its own separately authorized API access.

The receiver should verify the signature before processing the body. The signature uses the ASCII timestamp, a dot and the exact received bytes. Example receiver-side Python check with a five-minute clock allowance follows.

```python
import hmac
import os
import time

def authentic(headers, raw_body):
    stamp = headers.get("X-Reel-Timestamp", "")
    supplied = headers.get("X-Reel-Signature", "")
    if not stamp.isascii() or not stamp.isdigit() or len(stamp) > 12:
        return False
    if abs(time.time() - int(stamp)) > 300 or not supplied.isascii():
        return False
    key = os.environ["REEL_WEBHOOK_SECRET"].encode("ascii")
    message = stamp.encode("ascii") + b"." + raw_body
    expected = "sha256=" + hmac.digest(key, message, "sha256").hex()
    return hmac.compare_digest(supplied, expected)
```

Deduplicate accepted events by job ID. Return a 2xx response promptly. The sender sets a five-second socket timeout and follows no redirects. GET `/v1/jobs/{id}` exposes `notification` as `pending`, `sent` or `failed`. Failed delivery leaves the export accessible. There are no automatic retries. Keep the process running through delivery and poll the API to reconcile missed events.
