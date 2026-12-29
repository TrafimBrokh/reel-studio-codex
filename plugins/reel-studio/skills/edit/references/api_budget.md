# Limit generation costs

The local [Video API](video_api.md) can reserve a maximum price before each optional external generation step. The session defaults to zero. Set a ceiling of 0–1,000,000 integer USD cents at startup. Rendering uploaded media uses no reservations. The API has no built-in paid provider, stores no payment details and makes no purchases.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/video_api.py" --out "renders/capped session" --max-spend-cents 500
```

Upload a source and create a video as described in the API guide. Set `VIDEO_ID` to the returned job ID. Use a fixed, approved maximum price including any fees. Skip providers that cannot enforce this maximum. The example reserves 75 cents from a five-dollar session.

```sh
python3 -B - <<'PY'
import http.client, json, os

conn = http.client.HTTPConnection("127.0.0.1", 8766, timeout=10)
headers = {"Authorization": "Bearer " + os.environ["REEL_API_TOKEN"], "Content-Type": "application/json"}
route = "/v1/videos/" + os.environ["VIDEO_ID"] + "/budget"
conn.request("POST", route, json.dumps({"reservation": "illustration-1", "cents": 75}), headers)
response = conn.getresponse()
receipt = json.load(response)
conn.close()
if response.status >= 400 or not receipt["created"]:
    raise SystemExit("Stop and reconcile this reservation before proceeding")
print(receipt)
PY
```

Check `GET /v1/budget` for `maxSpendCents`, `reservedCents` and `remainingCents`. All videos in the same session share the ceiling. Each reservation requires a job ID, a name of 1–128 ASCII letters, digits or `._:-` and a positive integer price. Repeat the same name and price within the same job to get `created: false`. A changed price, disabled spending or an exceeded ceiling returns HTTP 409. Never proceed twice after a lost response. Reconcile ambiguous outcomes with the provider. Reservations persist for the session, including failures and unused amounts.

For a trusted Python integration, use `ops.budget.run(job_id, {"reservation": name, "cents": price}, generate)` **instead of** the reservation POST. It commits the reservation before invoking `generate(max_cents=price)` and blocks repeats. The adapter must enforce that limit and obtain the operator's separate approval for external uploads or charges. The local ledger cannot limit independent purchases, verify quotes or measure actual bills. Starting a new session creates a new cap.

To check a positive-cap session after shutdown, keep its private `generation.sqlite` file and run the read-only local audit.

```sh
python3 -B "$S/api_budget.py" "renders/capped session"
```
