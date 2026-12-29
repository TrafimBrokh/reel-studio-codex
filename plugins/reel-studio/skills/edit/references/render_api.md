# Local render API

Register trusted [timeline projects](timeline.md) and submit exports from another program on this Mac. Use a fresh output folder, a new credential for each session and a shell without command tracing. With the skill folder in `SKILL_DIR`, run the following from the media project root.

```sh
S="$SKILL_DIR/scripts"
export REEL_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
python3 -B "$S/render_api.py" --project intro=edit/project.json --out renders/api-01 --port 8765 &
api_pid=$!
```

Wait for the printed endpoint before starting a client in the same shell. Repeat `--project NAME=FILE.json` to register other projects at startup. The server validates and snapshots the timeline instructions once. Keep referenced media in place and unchanged. Restart with a fresh directory to register changed timelines. The token grants access to every registered export in this session. Keep it out of source control, URLs, logs and chat.

```sh
python3 - <<'PY'
import http.client, json, os, shutil, time
def request(path, data=None):
    connection = http.client.HTTPConnection("127.0.0.1", 8765, timeout=30)
    headers = {"Authorization": "Bearer " + os.environ["REEL_API_TOKEN"],
               "Content-Type": "application/json"}
    connection.request("POST" if data else "GET", path,
                       json.dumps(data) if data else None, headers)
    response = connection.getresponse()
    if response.status >= 400:
        raise RuntimeError(response.status, response.read())
    return response

job = json.load(request("/v1/jobs", {"project": "intro", "format": "mp4"}))
while job["state"] in ("queued", "running"):
    time.sleep(1)
    job = json.load(request("/v1/jobs/" + job["id"]))
if job["state"] == "done":
    with request(job["result"]) as response, open("intro-export.mp4", "xb") as target:
        shutil.copyfileobj(response, target)
else:
    raise RuntimeError(job)
PY
```

| Request | Response |
| --- | --- |
| GET `/v1/projects` | List of allowed aliases under `projects` |
| POST `/v1/jobs` | HTTP 202 and a job containing `id`, `format`, `state` and fractional `progress` |
| GET `/v1/jobs/{id}` | Current job and a relative `result` link on success |
| GET `/v1/jobs/{id}/result` | Video file on success, HTTP 409 while unavailable |

All endpoints require the bearer token. POST takes up to 4096 bytes of JSON with `project`, optional `format` (`mp4` or `webm`), `duck` (boolean) and `size` (even dimensions between 64 and 4096 pixels per side, such as `720x1280`). Input paths, arbitrary commands and callback addresses are never accepted through HTTP. The server rejects browser Origin headers. Use a local program or a trusted SSH tunnel forwarding the same port. Keep this loopback HTTP service off the public internet.

One worker processes up to eight outstanding jobs and 128 jobs per session. A full session or queue returns HTTP 429. Job IDs and status exist only for this process. Exports remain under `renders/api-01/{id}/`, including the project and reports. Error details stay in local `{id}.log` files when writable. After jobs finish, run `kill "$api_pid"` and `unset REEL_API_TOKEN` in the launching shell.

## Use a generated client

Import [the OpenAPI 3.1 contract](render.openapi.json) into a compatible client generator. Set the base URL to the server origin without `/v1`. Supply the session bearer token at runtime. Use a server-side client that sends a fixed content length and no `Origin` header. Call `listProjects`, `submitJob`, then `getJob` until the job reaches `done` or `error`. Stream `downloadResult` to a new file on success. Submitting twice creates two jobs. The optional [signed webhook](hooks.md) is a separate outbound request to a configured receiver.

The published contract includes no hosted endpoint. The renderer listens only on loopback. For an operator-managed deployment, use an approved authenticated HTTPS reverse proxy on the same host, with a restricted set of clients and no credential or media logging. Keep the upstream private. Forward only the documented routes with the session bearer token and the exact upstream `Host`, such as `127.0.0.1:8765`. Reject browser origins and enforce the request size limit at the proxy. Use separate gateway access controls such as client certificates. Every holder of a session token with gateway access can render and download every registered project in that session.
