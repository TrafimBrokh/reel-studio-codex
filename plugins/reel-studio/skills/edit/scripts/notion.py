"""Preview or explicitly exchange project briefs and weekly plans with Notion."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

from project import FRAME_RATES, frames, integer, number

VERSION = "2026-12-01"
MAX_BODY = 500_000
UNCONFIRMED = "Unconfirmed Notion response. Check the destination before retrying a write."


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def request(method, path, body):
    token = os.environ.get("REEL_NOTION_TOKEN", "")
    if not token or not token.isascii() or not token.isprintable() or " " in token:
        raise ValueError("Set REEL_NOTION_TOKEN to a valid Notion connection token")
    # HTTPSConnection does not follow redirects. Never surface response bodies on errors.
    conn = http.client.HTTPSConnection("api.notion.com", timeout=30)
    try:
        conn.request(method, path, body=body, headers={
            "Notion-Version": VERSION, "Content-Type": "application/json",
            "Authorization": "Bearer " + token})
        response = conn.getresponse()
        if response.status != 200:
            hint = "Check permissions and page access."
            if response.status == 429:
                wait = response.getheader("Retry-After", "")
                hint = f"Wait {wait} seconds." if wait.isdecimal() else "Wait before retrying."
            elif response.status >= 500:
                hint = UNCONFIRMED
            raise ValueError(f"Notion HTTP {response.status}. {hint}")
        data = response.read(8_000_001)
        if len(data) > 8_000_000:
            raise ValueError(UNCONFIRMED)
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError(UNCONFIRMED)
        return result
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError(UNCONFIRMED) from None
    finally:
        conn.close()


def local_text(path, suffixes, limit):
    if path.is_symlink() or not path.is_file() or path.suffix.lower() not in suffixes:
        raise ValueError("Choose a regular file ending in " + " or ".join(suffixes))
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"Input exceeds {limit} bytes")
    return raw.decode("utf-8-sig").strip()


def document(path):
    value = json.loads(local_text(path, (".json",), 16_000_000))
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def project_summary(path):
    # Read only numeric metadata. No file paths, clip text, markers or media leave the project.
    project = document(path)
    clips = project.get("clips")
    fps = project.get("fps", 30)
    if (project.get("version") != 2 or not isinstance(clips, list)
            or type(fps) is not int or fps not in FRAME_RATES):
        raise ValueError("Expected a Reel Studio v2 project with a supported fps")
    width = integer(project.get("width", 1080), 64, 4096, "width")
    height = integer(project.get("height", 1920), 64, 4096, "height")
    end = max((number(c["at"], 0, 86400, "at") + number(c["duration"], .5/fps, 86400, "duration")
               for c in clips), default=0)
    return f"{width} × {height} · {fps} fps · {frames(end, fps):.3f} s · {len(clips)} clips"


def checked(text):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ValueError("Expected non-empty text without NUL characters")
    token = os.environ.get("REEL_NOTION_TOKEN")
    if token and token in text:
        raise ValueError("Remove the connection token from the input")
    return text


def rich_text(text):
    # Each span stays below 2,000 UTF-16 code units even with emoji.
    checked(text)
    if len(text) > 100_000:
        raise ValueError("Shorten the text to 100,000 characters per block")
    return [{"type": "text", "text": {"content": text[i:i+1000]}}
            for i in range(0, len(text), 1000)]


def block(text, kind="paragraph"):
    return {"object": "block", "type": kind, kind: {"rich_text": rich_text(text)}}


def calendar_blocks(path):
    plan = document(path)
    days = plan.get("days")
    if not isinstance(days, list) or not 1 <= len(days) <= 7:
        raise ValueError("Expected a weekly plan with 1 to 7 days")
    yield block(" · ".join(checked(plan[k]) for k in ("product", "platform", "timezone")))
    metric = "Метрика" if plan.get("language") == "ru" else "Metric"
    for day in days:
        yield block(" · ".join(checked(day[k]) for k in ("date", "time", "angle")), "heading_3")
        hook, caption = checked(day["hook"]), checked(day["caption"])
        if not caption.startswith(hook):
            yield block(hook, "quote")
        yield block(caption)
        yield block(metric + " — " + checked(day["metric"]), "bulleted_list_item")


def write_plan(args):
    title = checked(args.title.strip())
    if len(title) > 200:
        raise ValueError("Choose a title of up to 200 characters")
    children = []
    if args.project:
        children.append(block(project_summary(args.project)))
    if args.brief:
        children.append(block(local_text(args.brief, (".md", ".txt"), MAX_BODY)))
    if args.calendar:
        children.extend(calendar_blocks(args.calendar))
    if not children:
        raise ValueError("Choose --project, --brief or --calendar")
    if args.command == "create":
        return "POST", "/v1/pages", {
            "parent": {"type": "page_id", "page_id": args.page},
            "properties": {"title": {"title": rich_text(title)}}, "children": children}
    children.insert(0, block(title, "heading_2"))
    return "PATCH", f"/v1/blocks/{args.page}/children", {"children": children}


def read_plan(args):
    params = {"page_size": integer(args.limit, 1, 100, "limit")}
    if args.cursor:
        params["start_cursor"] = checked(args.cursor)
    if args.command == "search":
        params.update(query=checked(args.query.strip()), filter={"property": "object", "value": "page"})
        return "POST", "/v1/search", params
    return "GET", f"/v1/blocks/{args.page}/children?" + urlencode(params), None


def plain(parts):
    return "".join(part.get("plain_text", "") for part in parts)


def read_result(command, result):
    if result.get("object") != "list" or not isinstance(result.get("results"), list):
        raise ValueError(UNCONFIRMED)
    items = []
    for row in result["results"]:
        if command == "search":
            if row.get("object") != "page" or row.get("in_trash"):
                continue
            props = row.get("properties", {}).values()
            title = next((plain(p["title"]) for p in props if p.get("type") == "title"), "")
            items.append({"id": row["id"], "title": title})
        else:
            kind = row.get("type", "unsupported")
            content = row.get(kind, {})
            text = plain(content.get("rich_text", [])) or content.get("title", "")
            item = {"id": row["id"], "type": kind, "text": text,
                    "has_children": row.get("has_children", False)}
            if kind == "to_do":
                item["checked"] = content.get("checked", False)
            items.append(item)
    return {"results": items, "next_cursor": result.get("next_cursor")}


def dispatch(args):
    writing = args.command in ("create", "append")
    method, path, payload = write_plan(args) if writing else read_plan(args)
    body = encode(payload) if payload is not None else None
    if body and len(body) > MAX_BODY:
        raise ValueError("Shorten the content to fit one Notion request")
    plan = {"method": method, "path": path, "payload": payload, "version": VERSION}
    if not writing:
        if not args.allow_read:
            return {"preview": True, **plan}
        return read_result(args.command, request(method, path, body))

    approval = hashlib.sha256(encode(plan)).hexdigest()[:20]
    if args.allow_write is None:
        return {"preview": True, "preview_id": approval, **plan}
    if args.allow_write != approval:
        raise ValueError("Preview the current content and destination before approving this write")
    result = request(method, path, body)
    if args.command == "create":
        if result.get("object") == "page" and result.get("id"):
            return {"created_page": result["id"], "parent": args.page}
    else:
        blocks = result.get("results")
        if (result.get("object") == "list" and isinstance(blocks, list)
                and len(blocks) == len(payload["children"])
                and all(b.get("object") == "block" and b.get("id") for b in blocks)):
            return {"page": args.page, "appended_blocks": [b["id"] for b in blocks]}
    raise ValueError(UNCONFIRMED)


def page_id(value):
    return str(UUID(value))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("search", "read", "create", "append"):
        sub = commands.add_parser(name, allow_abbrev=False)
        if name == "search":
            sub.add_argument("query", help="Non-empty page title search")
        else:
            sub.add_argument("page", type=page_id, help="Parent or destination page UUID")
        if name in ("read", "search"):
            sub.add_argument("--limit", type=int, default=25)
            sub.add_argument("--cursor", help="next_cursor from the previous result")
            sub.add_argument("--allow-read", action="store_true", help="Run this read on Notion")
        else:
            sub.add_argument("--title", required=True, help="Page title or appended section heading")
            sub.add_argument("--project", type=Path, help="Add numeric v2 project summary")
            source = sub.add_mutually_exclusive_group()
            source.add_argument("--brief", type=Path, help="UTF-8 .txt or .md as plain text")
            source.add_argument("--calendar", type=Path, help="Weekly plan.json")
            sub.add_argument("--allow-write", metavar="PREVIEW_ID", help="Send this reviewed preview")
    args = parser.parse_args(argv)
    try:
        result = dispatch(args)
        output = json.dumps(result, indent=2, ensure_ascii=False)
        token = os.environ.get("REEL_NOTION_TOKEN")
        if token and token in output:
            raise ValueError("The response contains the connection token")
    except (KeyError, TypeError, AttributeError, RecursionError, UnicodeError, json.JSONDecodeError):
        parser.error("Invalid input or API data. Check Notion before retrying a write.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(output)


if __name__ == "__main__":
    main()
