# Retry a Video API submission

Start a [local session](video_api.md), upload a source and set `MEDIA_ID` to its ID. Keep the same `REQUEST_ID` when repeating the Python block after a lost response.

```sh
S="$SKILL_DIR/scripts"
export REQUEST_ID="$(python3 -c 'import uuid; print(uuid.uuid4())')"
python3 -B - <<'PY'
import http.client, json, os

def call(method, route, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", 8766, timeout=120)
    headers = {"Authorization": "Bearer " + os.environ["REEL_API_TOKEN"]}
    if body is not None:
        headers.update({"Idempotency-Key": os.environ["REQUEST_ID"], "Content-Type": "application/json"})
    try:
        conn.request(method, route, body, headers)
        response = conn.getresponse()
        data = json.load(response)
        if response.status >= 400:
            raise RuntimeError(response.status, data)
        return data
    finally:
        conn.close()

brief = json.dumps({"media": [os.environ["MEDIA_ID"]], "prompt": "Square, 1 second"})
accepted = call("POST", "/v1/videos", brief)
print(call("GET", "/v1/videos/" + accepted["id"]))
PY
```

Send one optional `Idempotency-Key` header of 1–128 ASCII letters, digits or `._:-` on video job submissions. One key identifies the route and JSON payload, including media order. Object key order and whitespace between JSON tokens do not matter. A matching retry returns the original acceptance response. Poll each returned job ID for current state, including failures. Simultaneous duplicates share the same submission. A different request with the same key returns HTTP 409. Correct rejected requests and retry. A busy server can return HTTP 429 before processing a key.

The 24-hour window starts on acceptance and ends early if the local API session closes. A new session has new upload IDs and an empty key cache. Keep one session running and check the previous output directory before recreating work. The key applies to job creation only. Uploads and requests without the header retain their usual behaviour.
