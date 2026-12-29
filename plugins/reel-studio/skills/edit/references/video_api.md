# Local Video API

Upload source bytes, send a Russian or English brief, then download an MP4 or WebM and reopen the [editable timeline](timeline.md). The default [director](director.md) uses offline rules. Unknown words can be ignored. Check the timeline and watch the export. For pre-registered timelines use the separate [render API](render_api.md).

## Start a session

Use a fresh private directory and a shell without command tracing. Run this from the media project root on a Mac with the Reel Studio rendering prerequisites.

```sh
S="$SKILL_DIR/scripts"
export REEL_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -B "$S/video_api.py" --offline --out "renders/api session" --port 8766 &
api_pid=$!
```

The example forces offline parsing. To enable the [optional local model](director.md#optional-local-model), configure local-only Ollama, set `REEL_DIRECTOR_MODEL` before launch and omit `--offline`. This passes each brief and media metadata to the fixed loopback endpoint. Clients cannot change the model or endpoint.

Wait for the loopback address. In the same shell, run this client with an MP4 at least one second long. It streams the upload and download with fixed lengths. Choose a new filename for each export.

```sh
python3 - <<'PY'
import http.client, json, os, shutil, time
from pathlib import Path

def request(path, data=None, kind="application/json"):
    conn = http.client.HTTPConnection("127.0.0.1", 8766, timeout=120)
    headers = {"Authorization": "Bearer " + os.environ["REEL_API_TOKEN"], "Content-Type": kind}
    if isinstance(data, dict):
        data = json.dumps(data, ensure_ascii=False).encode()
    elif data is not None:
        headers["Content-Length"] = str(os.fstat(data.fileno()).st_size)
    conn.request("GET" if data is None else "POST", path, data, headers)
    response = conn.getresponse()
    if response.status >= 400:
        raise RuntimeError(response.status, response.read())
    return response

with Path("source.mp4").open("rb") as stream:
    source = json.load(request("/v1/media", stream, "video/mp4"))
job = json.load(request("/v1/videos", {
    "media": [source["id"]], "prompt": 'Square reel, 1 second, title "Hello", mute',
    "size": "720x720", "format": "mp4"
}))
video = "/v1/videos/" + job["id"]
print("Editable project", Path("renders/api session") / (job["id"] + ".json"))
while job["state"] in ("queued", "running"):
    time.sleep(1)
    job = json.load(request(video))
if job["state"] != "done":
    raise RuntimeError(job)
with request(job["result"]) as response, open("preview.mp4", "xb") as target:
    shutil.copyfileobj(response, target)
PY
```

For a revision, add these lines before the closing `PY`. Draw a red rectangle on one full canvas screenshot. The new job has its own ID and a `parent` pointing to the original. Poll and download it the same way.

```python
import base64
marked = base64.b64encode(Path("marked.png").read_bytes()).decode("ascii")
revision = json.load(request(video + "/revisions", {"notes": [
    {"screenshot": marked, "prompt": "Перемести заголовок сюда", "at": 0, "clip": "title"}
]}))
print(revision)
```

## Multiple versions in one request

Use the client above and upload any references separately, just like `source`. Supply one to five distinct image or video IDs in `references`. Midpoint colour measurements choose an approximate filter for the base footage. Reference footage and sound stay out of the result. Add `variants` to receive a `jobs` array of 1–20 independent renders in request order. Each has its own editable project. Omitting `variants` preserves the single job response.

```python
with Path("palette.png").open("rb") as stream:
    ref = json.load(request("/v1/media", stream, "image/png"))
brief = {"media": [source["id"]], "references": [ref["id"]], "prompt": "Square, 1 second"}
automatic = json.load(request("/v1/videos", dict(brief, variants=4, scope=["cut", "size"], seed=7)))
manual = json.load(request("/v1/videos", dict(brief, variants=[
    {"name": "First", "hook": "Start here"}, {"name": "Second", "hook": "Watch closely"}
])))
print([job["id"] for job in manual["jobs"]])
```

With a number, `scope` selects which parts can change. Defaults are `cut` (order and speed), `look` (unless references are supplied) and `size` (unless size is specified). Explicitly including `look` or `size` lets automatic choices override those settings. Automatic cuts longer than 30 minutes are retimed together to fit, including audio and text. If this would drop a one-frame cue, exceed source speed limits or require over 512 clips, that version keeps the original timing and any requested look or size changes. Small selections or restricted scopes can yield repeated results. With a list, use distinct names and the [manual variation fields](variations.md). Supply uploaded image or video IDs for `intro` and `outro`. Use clip IDs for `remove` and `replace`. Invalid entries reject the whole batch before rendering.

## Revise selected versions

Pass 1–20 unique job IDs and one [supported instruction](revise_project.md) of up to 2,000 characters. Add uploaded IDs with `media` for append or replace commands and `references` for matching. No ID is replaced. Every new job points to its parent.

```python
with Path("extra.mp4").open("rb") as stream:
    extra = json.load(request("/v1/media", stream, "video/mp4"))
ids = [job["id"] for job in manual["jobs"]]
changed = json.load(request("/v1/videos/revisions", {
    "ids": ids, "instruction": 'append media\ntitle "New opening"', "media": [extra["id"]]
}))
latest = changed["jobs"][0]["id"]
print(json.load(request(f"/v1/videos/{latest}/history")))
```

History lists the original through the chosen child in order with each job's uploaded media IDs, project path and completed export link when available. It excludes siblings. Other selections and earlier exports stay intact.

## Re-export saved edits

Submit existing IDs with `size`, `format` or both. Each new job keeps the source timeline and links to the selected parent. A change in aspect ratio can affect cropping. Review the new timeline and export before publishing.

```python
exports = json.load(request("/v1/videos/exports", {
    "ids": [latest], "size": "1080x1080", "format": "webm"
}))
print(exports["jobs"][0])
```

## Resumable uploads

For files up to 10 GiB use the [multipart client](multipart_upload.md) with the same token. It sends fixed-length 16 MiB parts and a shorter final part. Up to 16 uploads may be in progress. Resume within this session. Completion consumes the staged upload after checksum verification. If media validation then fails, restart with a valid file.

```sh
python3 -B "$S/multipart_upload.py" "large source.mov" --port 8766
```

## Import authorised links

Disabled by default. Launch with a separate `--allow-import-host` for each trusted exact hostname. This enables every client with the session token to request that host. For example, `--allow-import-host drive.google.com` permits Drive folder links with the server operator’s `REEL_GOOGLE_DRIVE_TOKEN`. Review [provider access, limits and supported links](stream_import.md) first. Use an adequate client timeout for large imports.

```python
uploads = json.load(request("/v1/media/import", {"url": "https://drive.google.com/drive/folders/FOLDER_ID"}))
print(uploads["media"])
```

## Safe job retries

Set a single [Idempotency-Key](api_ops.md) header on video creation, markup, revision and export requests. In this session the same key, endpoint and JSON return the original acceptance receipt for 24 hours. Different work with the same key returns HTTP 409. Poll each returned ID for current status. Uploads and imports have separate semantics.

## Completion notifications

Opt in at launch with `--webhook` and an independent `REEL_WEBHOOK_SECRET`. [Signed notification delivery](api_notifications.md) retries up to 12 attempts in total. The receiver gets only the event, job ID and format. Poll the job for notification status and attempt count. Without this option, no webhook is sent.

## Generation limits

The default session ceiling is zero. Start with `--max-spend-cents` to allow [cost reservations](api_budget.md) for a trusted generator. Check `GET /v1/budget` and reserve a maximum price via `POST /v1/videos/{id}/budget`. Reservations are local ledger entries. The API makes no purchases and cannot enforce limits on external operations that bypass this check.

## Verify the brief

Check `job["report"]` for `checks`, `assumptions`, `unmet` and `unknown`. Poll again after rendering for file metadata checks. A successful export can still have unmet requirements. These offline checks compare all versions against the original prompt, including intentional changes made in later revisions. A new export size or format updates that expectation. Review creative choices manually. [Gap checks and optional stock search](brief_report.md) are available separately. The API never fetches stock automatically.

## Contract and limits

Use the [OpenAPI 3.1 contract](video.openapi.json). Every request needs the session bearer token and a local Host. Browser Origin headers and chunked request bodies are rejected. Only use trusted local clients and media. Keep the token out of URLs, logs and chat. Anyone holding it can submit work and access session results. This service is for one operator on loopback. Keep it off public networks.

| Request | Behaviour |
| --- | --- |
| POST `/v1/media` | Send one raw file with the exact MIME type. HTTP 201 returns its opaque `id`. |
| POST `/v1/videos` | Send JSON with 1–200 uploaded IDs in `media`, at least one visual, and a `prompt` up to 8,000 characters. Optional `format` defaults to `mp4`. Optional `size` overrides the canvas with even dimensions from 64 to 4096 pixels per side. HTTP 202 returns the job. |
| GET `/v1/videos/{id}` | Poll `state` and fractional `progress`. Successful jobs include the `result` path. |
| GET `/v1/videos/{id}/project` | Fetch v2 JSON immediately. The same file is saved at `{id}.json` next to `media/`. Keep both together. |
| POST `/v1/videos/{id}/revisions` | Send 1–8 [markup notes](markup.md) as JSON under `notes`. Allow 8 MiB total base64 inside a 9 MiB body. HTTP 202 returns a separate job. |
| GET `/v1/videos/{id}/result` | Stream the finished export. HTTP 409 means no completed file. |

Raw one-request uploads accept MP4, MOV, WebM, PNG, JPEG, WAV, MP3 or M4A up to 512 MiB each, 8192 pixels per side and three hours. The total duration of selected videos, including references and alternate footage, must fit three hours per version. One UTF-8 SRT per edit can be supplied as `application/x-subrip` up to 1 MiB and 512 cues. Use output timings. The brief body limit is 256 KiB. Projects can contain up to 512 clips and run up to 1,800 seconds. Only uploaded IDs select files. Video requests cannot supply local paths, command arguments, provider settings or remote sources.

One session allows 512 uploads, 128 jobs, two concurrent submissions and 40 outstanding renders. One worker renders in order. HTTP 429 indicates a capacity limit. Render diagnostics stay in local `{id}.log` files on failure. After all jobs finish, run `kill "$api_pid"` and `unset REEL_API_TOKEN`. Server IDs expire when the process exits. Uploaded files, projects and exports remain in the session directory. Keep it private and unchanged while the server is running.
