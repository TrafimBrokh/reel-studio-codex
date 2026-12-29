"""HTTPS transport for the YouTube Data and Analytics APIs. Never follows redirects."""
import http.client
import json
import os
import re
from urllib.parse import urlencode, urlsplit

API = "https://youtube.googleapis.com/youtube/v3/"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
MAX_BYTES = 8 * 1024 * 1024


def video_id(value):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", value):
        raise ValueError("Expected an 11-character YouTube video ID")
    return value


def request(method, url, *, data=None, headers=None, session=False):
    """Keep the read-only Analytics endpoint separate from uploads and the Data API."""
    try:
        parts = urlsplit(url)
        analytics = (parts.netloc == "youtubeanalytics.googleapis.com" and parts.path == "/v2/reports"
                     and method == "GET" and data is None and not session)
        regular = (parts.netloc in ("www.googleapis.com", "youtube.googleapis.com") and
                   (parts.path == "/upload/youtube/v3/videos" or
                    (method != "PUT" and parts.path.startswith("/youtube/v3/"))))
        if parts.scheme != "https" or parts.fragment or not (regular or analytics):
            raise ValueError
        target = parts.path + ("?" + parts.query if parts.query else "")
        if any(ord(c) < 33 or ord(c) > 126 for c in target):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Invalid YouTube endpoint") from None
    token = os.environ.get("YOUTUBE_ACCESS_TOKEN", "")
    if not re.fullmatch(r"[!-~]+", token):
        raise ValueError("Set YOUTUBE_ACCESS_TOKEN to a valid OAuth access token")
    metadata = dict(headers or {})
    metadata["Authorization"] = "Bearer " + token
    if isinstance(data, dict):
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        metadata["Content-Type"] = "application/json; charset=UTF-8"
    conn = http.client.HTTPSConnection(parts.netloc, timeout=120)
    try:
        conn.request(method, target, body=data, headers=metadata)
        response = conn.getresponse()
        if response.status not in (200, 201, 204):
            raise ValueError(f"YouTube HTTP {response.status}. Check permissions, quota and request.")
        if session:
            location = response.getheader("Location")
            if not location:
                raise ValueError("YouTube did not return an upload endpoint")
            return location
        if response.status == 204:
            return {}
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("YouTube response too large")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError("Unexpected YouTube response")
        return result
    except (OSError, http.client.HTTPException, json.JSONDecodeError, UnicodeError):
        raise ValueError("YouTube request interrupted. Check remote state before retrying.") from None
    finally:
        conn.close()


def api(resource, params, body=None):
    return request("GET" if body is None else "POST",
                   API + resource + "?" + urlencode(params), data=body)


def run(parser, action):
    args = parser.parse_args()
    try:
        result = action(args)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2, ensure_ascii=False))
