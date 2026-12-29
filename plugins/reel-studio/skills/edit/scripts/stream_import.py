"""Stream authorized media from explicitly enabled HTTPS origins, Drive or Dropbox."""
import argparse
import http.client
import ipaddress
import json
import os
import re
import secrets
import socket
import ssl
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from PIL import Image

import dropbox_media
import gdrive
from project import media_info
from transfer_http import MIB, ORIGINS, metadata, run_cli

LIMIT = 10240 * MIB
EXTENSIONS = {".mp4", ".mov", ".webm", ".png", ".jpg", ".wav", ".mp3", ".m4a"}
SOCIAL = ("youtube.com", "youtu.be", "googlevideo.com", "instagram.com", "cdninstagram.com",
          "tiktok.com", "tiktokcdn.com", "tiktokv.com", "fbcdn.net")
DRIVE_FIELDS = "id,name,size,mimeType,resourceKey,capabilities(canDownload)"


def _public(addr):
    ip = ipaddress.ip_address(addr)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 4:
        return not any(ip in ipaddress.ip_network(net) for net in ("192.0.0.0/24", "192.88.99.0/24"))
    # Exclude transition mechanisms, special allocations and documentation addresses.
    return (ip in ipaddress.ip_network("2000::/3") and
            not any(ip in ipaddress.ip_network(net) for net in ("2001::/23", "2002::/16", "3fff::/20")))


class PublicHTTPS(http.client.HTTPSConnection):
    """Connect to a checked sockaddr without resolving the hostname a second time."""
    def connect(self):
        answers = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        if not answers or any(not _public(row[4][0]) for row in answers):
            raise ValueError("Only public destinations are allowed")
        for family, kind, proto, _, addr in answers:
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(self.timeout)
                sock.connect(addr)
            except OSError:
                sock.close()
                continue
            with sock:
                self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
            return
        raise ValueError("Cannot connect to media host")


@contextmanager
def _response(host, path, *, service=False, headers=None, method="GET"):
    fields = dict(headers or {})
    if service:
        key = ORIGINS[host]
        token = os.environ.get(key, "").strip()
        if not token or not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError(f"Set a valid OAuth access token in {key}")
        fields["Authorization"] = "Bearer " + token
    conn = PublicHTTPS(host, timeout=60)
    try:
        conn.request(method, path, headers=fields)
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError(f"Import failed with HTTP {response.status}. Redirects are disabled.")
            yield response
    except (http.client.HTTPException, OSError, UnicodeError):
        raise ValueError("Media transfer interrupted") from None
    finally:
        conn.close()


def _split(source, allowed_hosts):
    if (not isinstance(source, str) or len(source) > 8192 or not source.isascii()
            or not source.isprintable() or any(char in source for char in " #\\")):
        raise ValueError("Use a percent-encoded HTTPS media URL")
    url = urlsplit(source)
    host = url.netloc.lower()
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if (url.scheme != "https" or not re.fullmatch(rf"(?:{label}\.)+[a-z]{{2,63}}", host)
            or not url.path.startswith("/") or url.path.startswith("//")
            or host not in allowed_hosts or any(host == h or host.endswith("." + h) for h in SOCIAL)):
        raise ValueError("Choose an explicitly allowed HTTPS media host")
    return url


def _suffix(name):
    ext = Path(name).suffix.lower()
    return ".jpg" if ext == ".jpeg" else ext


def _drive_headers(file_id, key):
    return {"X-Goog-Drive-Resource-Keys": file_id + "/" + gdrive.drive_id(key)} if key else {}


def _drive_files(url, max_files, max_bytes):
    match = re.fullmatch(r"/(drive/(?:u/[0-9]+/)?folders|file/d)/([\w-]+)(?:/view)?/?", url.path)
    if not match:
        raise ValueError("Expected a Google Drive folder or shared file URL")
    folder = match[1] != "file/d"
    target = gdrive.drive_id(match[2])
    query = parse_qs(url.query, max_num_fields=32)
    key = query.get("resourcekey", query.get("resourceKey", [""]))[0]
    headers = _drive_headers(target, key)
    params = {"supportsAllDrives": "true", "fields": DRIVE_FIELDS}
    route = gdrive.FILES
    if folder:
        params.update(q=f"'{target}' in parents and trashed = false", pageSize=100,
                      orderBy="name_natural", includeItemsFromAllDrives="true",
                      fields=f"nextPageToken,incompleteSearch,files({DRIVE_FIELDS})")
    else:
        route += "/" + target
    files = {}
    for _ in range(20):
        with _response(gdrive.HOST, route + "?" + urlencode(params),
                       service=True, headers=headers) as res:
            page = metadata(res)
        entries = page.get("files") if folder else [page]
        if not isinstance(entries, list) or page.get("incompleteSearch"):
            raise ValueError("Incomplete Drive listing")
        for item in entries:
            if item.get("mimeType", "").startswith("application/vnd.google-apps."):
                continue
            suffix = _suffix(item["name"])
            if suffix not in EXTENSIONS:
                continue
            file_id = gdrive.drive_id(item["id"])
            if not folder and file_id != target:
                raise ValueError("Unexpected Drive file")
            size = int(item.get("size", 0))
            if not 0 < size <= max_bytes or item.get("capabilities", {}).get("canDownload") is not True:
                raise ValueError("A Drive file exceeds the limit or cannot be downloaded")
            file_key = item.get("resourceKey") or (key if not folder else "")
            path = gdrive.FILES + "/" + file_id + "?alt=media&supportsAllDrives=true"
            files[file_id] = (suffix, size, _response(gdrive.HOST, path, service=True,
                                                      headers=_drive_headers(file_id, file_key)))
            if len(files) > max_files:
                raise ValueError("Too many media files in Drive folder")
        if not folder or not page.get("nextPageToken"):
            if not files:
                raise ValueError("No supported media in Drive link")
            return list(files.values())
        params["pageToken"] = page["nextPageToken"]
    raise ValueError("Choose a smaller Drive folder")


def _sources(url, max_files, max_bytes):
    host = url.hostname
    if host == "drive.google.com":
        try:
            return _drive_files(url, max_files, max_bytes)
        except (KeyError, AttributeError, TypeError, OverflowError):
            raise ValueError("Malformed Drive metadata") from None
    suffix = _suffix(unquote(url.path))
    if suffix not in EXTENSIONS:
        raise ValueError("Choose a supported media file URL with an extension")
    if host in ("dropbox.com", "www.dropbox.com"):
        if not re.fullmatch(r"/(?:s|scl/fi)/[\w-]+/[^/]+", url.path):
            raise ValueError("Use a Dropbox shared file link")
        headers = {"Dropbox-API-Arg": json.dumps({"url": url.geturl()})}
        response = _response(dropbox_media.CONTENT, "/2/sharing/get_shared_link_file",
                             method="POST", headers=headers, service=True)
    else:
        response = _response(host, url.path + ("?" + url.query if url.query else ""))
    return [(suffix, None, response)]


def _copy(response, target, expected, limit):
    length = response.getheader("Content-Length")
    if length is not None:
        if not re.fullmatch("[0-9]{1,14}", length) or not 0 < int(length) <= limit:
            raise ValueError("Invalid media size or file too large")
        if expected is not None and int(length) != expected:
            raise ValueError("Media size changed")
        expected = int(length)
    with target.open("xb") as out:
        while True:
            part = response.read(min(MIB, limit - out.tell() + 1))
            if not part:
                break
            if len(part) + out.tell() > limit:
                raise ValueError("Media file too large")
            out.write(part)
        if not out.tell() or (expected is not None and expected != out.tell()):
            raise ValueError("Incomplete media transfer")


def fetch_source(source, destination, *, allowed_hosts=(), max_bytes=LIMIT, max_files=200):
    """Return fresh local paths. No file is published until the whole batch passes probing."""
    if (type(max_files) is not int or not 1 <= max_files <= 200
            or type(max_bytes) is not int or not 1 <= max_bytes <= LIMIT):
        raise ValueError("Choose 1 to 200 files and a positive limit up to 10 GiB")
    if isinstance(allowed_hosts, str):
        raise ValueError("Provide a collection of exact hostnames")
    url = _split(source, {host.lower() for host in allowed_hosts})
    folder = Path(destination)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        staged = []
        batch = secrets.token_hex(8)
        for i, (suffix, size, response) in enumerate(_sources(url, max_files, max_bytes), 1):
            target = Path(temp) / f"import-{batch}-{i:03d}{suffix}"
            with response as body:
                _copy(body, target, size, max_bytes)
            try:
                if suffix in (".png", ".jpg"):
                    with Image.open(target, formats=["PNG" if suffix == ".png" else "JPEG"]) as image:
                        image.verify()
                media_info(target)
            except (ValueError, KeyError, RuntimeError, OSError, SyntaxError, Image.DecompressionBombError):
                raise ValueError("Invalid or unsupported media") from None
            staged.append(target)
        results = []
        try:
            for path in staged:
                os.link(path, folder / path.name)
                results.append(folder / path.name)
        except OSError:
            for path in results:
                path.unlink(missing_ok=True)
            raise
        return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("url")
    parser.add_argument("--out", type=Path, required=True, help="Local output directory")
    parser.add_argument("--allow-host", action="append", required=True, help="Exact source hostname")
    parser.add_argument("--max-mib", type=int, default=LIMIT // MIB)
    parser.add_argument("--max-files", type=int, default=200)

    def dispatch(args):
        paths = fetch_source(args.url, args.out, allowed_hosts=args.allow_host,
                             max_files=args.max_files, max_bytes=args.max_mib * MIB)
        return {"imported": [str(path) for path in paths]}

    run_cli(parser, dispatch, argv)


if __name__ == "__main__":
    main()
