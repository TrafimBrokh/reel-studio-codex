"""Find short CC0 Freesound effects and optionally save one preview with credit."""
import argparse
import datetime
import http.client
import json
import os
import re
import secrets
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import sfx

API = "https://freesound.org/apiv2/"
CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
FIELDS = "id,name,username,license,category,category_code,tags,description,duration,is_remix,is_explicit"
FILTER = 'license:"Creative Commons 0" category:"Sound effects" duration:[0.05 TO 10]'
MAX_BYTES = 2 * 1024 * 1024
MUSIC = re.compile(
    r"\b(?:music\w*|songs?|soundtrack\w*|melod\w*|rhythm\w*|loops?|beats?|bpm|remix\w*|"
    r"instrument\w*|singing|vocals?|guitar\w*|piano\w*|drums?|percussion|violin|chords?|"
    r"sample\s*packs?|музык\w*|песн\w*|мелоди\w*|гитар\w*|фортепиано)\b", re.I)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected Freesound redirect")


def _read(request):
    try:
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=15) as response:
            length = response.headers.get("Content-Length")
            if length and int(length) > MAX_BYTES:
                raise ValueError("Freesound response exceeds 2 MiB")
            data = response.read(MAX_BYTES + 1)
            if (response.status != 200 or not data or len(data) > MAX_BYTES or
                    (length and len(data) != int(length))):
                raise ValueError("Invalid Freesound response size or status")
            return data
    except urllib.error.HTTPError as error:
        raise ValueError(f"Freesound HTTP {error.code}. Check API access and rate limits.") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("Freesound connection failed") from None


def _api(path, **params):
    key = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
        raise ValueError("Set FREESOUND_API_KEY in the local process environment")
    request = urllib.request.Request(API + path + "?" + urllib.parse.urlencode(params))
    request.add_unredirected_header("Authorization", "Token " + key)
    data = _read(request)
    if key.encode() in data:
        raise ValueError("Unexpected Freesound response")
    response = json.loads(data)
    if not isinstance(response, dict):
        raise ValueError("Invalid Freesound response")
    return response


def _valid_id(value):
    return type(value) is int and 0 < value < 10**12


def _effect(item):
    """Check the same metadata on search and again immediately before preview."""
    if not isinstance(item, dict) or not _valid_id(item.get("id")):
        return None
    name, author = item.get("name"), item.get("username")
    tags, duration = item.get("tags"), item.get("duration")
    if (item.get("license") not in (CC0, CC0.replace("https:", "http:"), "Creative Commons 0")
            or item.get("category") != "Sound effects"
            or item.get("category_code") not in ("fx-o", "fx-v", "fx-m", "fx-h", "fx-a", "fx-n", "fx-el")
            or item.get("is_remix") is not False or item.get("is_explicit") is not False
            or type(duration) not in (float, int) or not .05 <= duration <= 10
            or not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)
            or not all(isinstance(s, str) and s.strip() and s.isprintable() for s in (name, author))
            or not isinstance(item.get("description"), str)):
        return None
    text = " ".join([name, item["description"], *tags])
    if MUSIC.search(text.replace("_", " ")):
        return None
    source = f"https://freesound.org/s/{item['id']}/"
    return dict(id=item["id"], name=name, creator=author, duration=duration,
                category=item["category_code"], source=source, license=CC0,
                credit=f"{name} by {author} on Freesound ({source}) · CC0 1.0")


def search(query, limit=8, page=1):
    if (not isinstance(query, str) or not 1 <= len(query.strip()) <= 120 or not query.isprintable()
            or MUSIC.search(query.replace("_", " "))):
        raise ValueError("Describe a non-musical sound effect in 1–120 characters")
    if type(limit) is not int or not 1 <= limit <= 20 or type(page) is not int or not 1 <= page <= 100:
        raise ValueError("Choose 1–20 results and a page from 1 to 100")
    result = _api("search/", query=query.strip(), filter=FILTER, fields=FIELDS,
                  page=page, page_size=limit)
    if not isinstance(result.get("results"), list):
        raise ValueError("Invalid Freesound search response")
    matches = [_effect(item) for item in result["results"][:limit]]
    return dict(results=[item for item in matches if item], page=page,
                more=bool(result.get("next")) and page < 100)


def _decode(data, path, seconds):
    # Force MP3 on stdin. Only freshly decoded PCM reaches the browser or project.
    try:
        pcm = subprocess.run(
            ["ffmpeg", "-v", "error", "-xerror", "-protocol_whitelist", "pipe", "-f", "mp3",
             "-i", "pipe:0", "-map", "0:a:0", "-t", "10.25", "-ac", "2", "-ar", "48000",
             "-f", "s16le", "pipe:1"], input=data, capture_output=True, timeout=15, check=True,
            env={k: v for k, v in os.environ.items() if k != "FREESOUND_API_KEY"}).stdout
    except subprocess.SubprocessError:
        raise ValueError("Could not decode the Freesound MP3 preview") from None
    duration = len(pcm) / (4 * 48000)
    if not pcm or abs(duration - seconds) > .15:
        raise ValueError("Preview does not match the reported sound duration")
    with path.open("xb") as file, wave.open(file, "wb") as stream:
        stream.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        stream.writeframes(pcm)
    return duration


def _preview(sound_id, path, confirm_sfx):
    if not _valid_id(sound_id) or confirm_sfx is not True:
        raise ValueError("Select one sound ID and confirm it is a non-musical effect")
    item = _api(f"sounds/{sound_id}/", fields=FIELDS + ",previews")
    credit = _effect(item)
    if not credit or credit["id"] != sound_id:
        raise ValueError("This sound is not eligible for CC0 effect preview")
    previews = item.get("previews")
    url = previews.get("preview-hq-mp3") if isinstance(previews, dict) else None
    pattern = (r"https://(?:cdn\.freesound\.org|freesound\.org/data)/previews/"
               rf"[0-9]+/{sound_id}_[0-9]+-hq\.mp3")
    if not isinstance(url, str) or not re.fullmatch(pattern, url):
        raise ValueError("Unsupported Freesound preview URL")
    seconds = _decode(_read(urllib.request.Request(url)), path, credit["duration"])
    return dict(credit, variant="preview-hq-mp3", wav_seconds=seconds,
                retrieved=datetime.datetime.now(datetime.timezone.utc).isoformat())


def _save_credit(path, info):
    with path.with_suffix(".credit.json").open("x", encoding="utf-8") as file:
        json.dump(dict(info, file=path.name), file, ensure_ascii=False, indent=2)
        file.write("\n")


def download(sound_id, output, confirm_sfx=False):
    """Publish a new WAV and sidecar, never replacing an existing file or link."""
    output = Path(output).expanduser().absolute()
    sidecar = output.with_suffix(".credit.json")
    if output.suffix.lower() != ".wav":
        raise ValueError("Choose a .wav output path")
    if any(p.exists() or p.is_symlink() for p in (output, sidecar)):
        raise FileExistsError("Choose a new WAV and credit path")
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        path = Path(temp) / output.name
        info = _preview(sound_id, path, confirm_sfx)
        _save_credit(path, info)
        os.link(path.with_suffix(".credit.json"), sidecar)
        try:
            os.link(path, output)
        except OSError:
            sidecar.unlink()
            raise
    return dict(info, output=str(output))


def handle(session, data):
    action = data.get("action")
    if action == "search":
        return search(data.get("query"), page=data.get("page", 1))
    if action == "preview":
        path = session.cache / ("freesound-" + secrets.token_hex(12) + ".wav")
        info = _preview(data.get("id"), path, data.get("confirm_sfx"))
        with session.lock:
            src = session.serve(path)
            if not hasattr(session, "freesound_previews"):
                session.freesound_previews = {}
            cache = session.freesound_previews
            cache[src] = (path, info)
            if len(cache) > 8:
                old = next(iter(cache))
                session.files.pop(old, None)
                cache.pop(old)[0].unlink(missing_ok=True)
        return dict(src=src, info=info)
    if action == "import":
        with session.lock:
            preview = getattr(session, "freesound_previews", {}).get(data.get("src"))
            if not preview:
                raise ValueError("Preview this effect first")
            path, info = preview
            name = f"freesound-{info['id']}-{secrets.token_hex(6)}.wav"
            output = session.storage / name
            _save_credit(output, info)
            try:
                with path.open("rb") as stream:
                    asset = session.upload(name, stream, path.stat().st_size)
            except Exception:
                output.with_suffix(".credit.json").unlink(missing_ok=True)
                raise
            return dict(asset=asset, info=info)
    raise ValueError("Unknown Freesound action")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    find = modes.add_parser("search", help="Request metadata only")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=8)
    find.add_argument("--page", type=int, default=1)
    get = modes.add_parser("download", help="Import one selected MP3 preview as WAV with credit")
    get.add_argument("id", type=int)
    get.add_argument("--confirm-sfx", action="store_true", required=True,
                     help="Confirm the selected ID is a non-musical effect")
    demo = modes.add_parser("demo", help="Generate a local test click without Freesound or a key")
    for mode in (demo, get):
        mode.add_argument("--out", "-o", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.action == "search":
            result = search(args.query, args.limit, args.page)
        elif args.action == "demo":
            result = dict(output=str(sfx.create("click", args.out)), origin="Local synthetic click")
        else:
            result = download(args.id, args.out, args.confirm_sfx)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
