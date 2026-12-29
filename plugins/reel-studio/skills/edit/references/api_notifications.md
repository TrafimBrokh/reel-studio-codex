# Retrying Video API webhooks

Only enable notifications for one explicitly approved public HTTPS receiver. Set the [Video API token](video_api.md), `REEL_WEBHOOK_URL` and an independent `REEL_WEBHOOK_SECRET` through a private shell or secret store. Share that signing secret securely with the receiver. Use 32–128 random ASCII letters, digits, underscores or hyphens. Keep credentials out of the endpoint and command line.

```sh
S="$SKILL_DIR/scripts"
: "${REEL_WEBHOOK_SECRET:?Configure a separate signing secret}"
: "${REEL_WEBHOOK_URL:?Configure the approved endpoint}"
python3 -B "$S/video_api.py" --out "renders/event session" --webhook "$REEL_WEBHOOK_URL"
```

Omit `--webhook` for local operation without notifications. Only the operator can choose the receiver. Use a public DNS name with a direct HTTPS path, no query, fragment, credentials or redirects. Every attempt checks DNS answers, connects directly to a checked public address and verifies the certificate against the original hostname.

Each finished export produces one POST containing only `event` (`video.done` or `video.error`), job `id` and `format`. Verify `X-Reel-Timestamp` and `X-Reel-Signature` over the exact bytes with the [receiver example](hooks.md). Deduplicate by job ID and return a 2xx promptly. A timeout can cause retries even after successful receipt. Failed delivery leaves the export available. Poll `GET /v1/videos/{id}` for `notification` (`pending`, `sent` or `failed`) and `notificationAttempts`.

A separate worker attempts delivery up to 12 times in total. The first retry waits five seconds. Delays double up to one hour. The private session file `notifications.sqlite` stores event fields, receiver URL digest and delivery state. Keep the directory private and unchanged. If the server exits before delivery, wait until it has stopped and run the following command with the original endpoint and secret.

```sh
python3 -B "$S/api_notifications.py" "renders/event session" --resume --webhook "$REEL_WEBHOOK_URL"
```

This command waits for outstanding retries, prints delivery counts and exits with status 1 if any reached their limit. A send interrupted mid-attempt counts towards the limit and can delay recovery by a minute. Only queued notifications survive. The command cannot restart renders, recover unrecorded events or restore the API session. Check local outputs if the process or disk failed. The separate Render API entry point `hooks.py` retains its existing single-attempt behaviour.
