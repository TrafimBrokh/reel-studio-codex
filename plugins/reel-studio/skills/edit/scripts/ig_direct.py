"""Inspect Instagram Direct or reply to a single recent incoming message."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import json
import os
import re
import sys
import time
from urllib.parse import quote, urlencode

from instagram import numeric


def opaque(value):
    """Graph conversation and message IDs are opaque and can be base64."""
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_:+/-]{1,2048}={0,2}", value):
        raise ValueError("Invalid Instagram conversation or message ID")
    return value


def request(path, body=None):
    version = os.getenv("REEL_META_VERSION", "")
    token = os.getenv("REEL_IG_DIRECT_TOKEN", "")
    if not re.fullmatch(r"v[0-9]{1,3}\.0", version) or not re.fullmatch(r"[!-~]{1,4096}", token):
        raise ValueError("Set REEL_META_VERSION and an Instagram Login REEL_IG_DIRECT_TOKEN")
    headers = {"Authorization": "Bearer " + token}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPSConnection("graph.instagram.com", timeout=30)
    failure = "Unverified Instagram response. Check Direct before retrying."
    try:
        conn.request("GET" if data is None else "POST", f"/{version}/{path}", data, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Instagram HTTP {response.status}. Check Direct before retrying.")
        result = json.loads(response.read(1_000_000))
        if not isinstance(result, dict) or "error" in result:
            raise ValueError(failure)
        return result
    except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError):
        raise ValueError(failure) from None
    finally:
        conn.close()


def timestamp(value):
    try:
        if re.fullmatch(r"[0-9]{1,11}", str(value)):
            return datetime.fromtimestamp(int(value), tz=timezone.utc)
        date = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if date.tzinfo is not None:
            return date.astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        pass
    raise ValueError("Missing or invalid Instagram timestamp")


def rows(page):
    data = page.get("data") if isinstance(page, dict) else None
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise ValueError("Invalid Instagram list")
    return data


def thread(conversation):
    path = quote(opaque(conversation), safe="")
    result = request(path + "?fields=id,is_owner,messages")
    if result.get("id") != conversation:
        raise ValueError("Could not verify the conversation")
    return rows(result.get("messages")), result.get("is_owner", True) is True


def detail(account, message_id, private=False):
    fields = "id,created_time,from,to" + (",message" if private else "")
    item = request(quote(opaque(message_id), safe="") + "?fields=" + fields)
    sender, targets = item.get("from"), rows(item.get("to"))
    if item.get("id") != message_id or not isinstance(sender, dict) or len(targets) != 1:
        raise ValueError("Expected one verified message between two people")
    source = numeric(sender.get("id"))
    target = numeric(targets[0].get("id"))
    if source == target or account not in (source, target):
        raise ValueError("Message does not belong to this Instagram account")
    incoming = target == account
    output = {"message_id": message_id, "created_time": timestamp(item.get("created_time")).isoformat(),
              "direction": "incoming" if incoming else "outgoing",
              "contact_id": source if incoming else target}
    if private:
        contact = sender if incoming else targets[0]
        for key, value in (("username", contact.get("username")), ("text", item.get("message"))):
            if isinstance(value, str):
                output[key] = value
    return output


def listing(account, conversation=None, limit=5, fetch=False, private=False):
    numeric(account)
    if not 1 <= limit <= 20:
        raise ValueError("Choose a limit from 1 to 20")
    if conversation is not None:
        opaque(conversation)
    if not fetch:
        return dict(dry_run=True, account=account, conversation=conversation, limit=limit,
                    show_private=private)
    if conversation is None:
        params = urlencode(dict(platform="instagram", fields="id,updated_time", limit=limit))
        page = request(account + "/conversations?" + params)
        result = [{"conversation": opaque(row.get("id")),
                   "updated_time": timestamp(row.get("updated_time")).isoformat()}
                  for row in rows(page)[:limit]]
        return dict(account=account, conversations=result)
    messages, _ = thread(conversation)
    result = []
    for row in messages[:limit]:
        time.sleep(0.55)  # Meta allows two Conversations API calls per second per account.
        result.append(detail(account, row.get("id"), private))
    return dict(account=account, conversation=conversation, messages=result)


def reply(account, conversation, inbound, recipient, text, confirm_recipient=None, confirm_reply=None):
    if numeric(account) == numeric(recipient):
        raise ValueError("Cannot reply to the sending account")
    if not text.strip() or len(text.encode("utf-8")) > 1000:
        raise ValueError("Provide nonempty text of at most 1000 UTF-8 bytes")
    plan = dict(account=account, conversation=opaque(conversation),
                inbound=opaque(inbound), recipient=recipient)
    digest = hashlib.sha256(json.dumps(dict(plan, text=text), sort_keys=True).encode()).hexdigest()
    if confirm_recipient is None and confirm_reply is None:
        return dict(plan, dry_run=True, confirmation=digest, text_bytes=len(text.encode("utf-8")))
    if confirm_recipient != recipient or confirm_reply != digest:
        raise ValueError("Confirm the exact recipient and unchanged draft using both preview values")

    messages, owner = thread(conversation)
    if not owner or not messages or messages[0].get("id") != inbound:
        raise ValueError("Check conversation ownership and review the latest message again")
    latest = detail(account, inbound)
    if latest["direction"] != "incoming" or latest["contact_id"] != recipient:
        raise ValueError("The latest message must come from the confirmed recipient")
    age = datetime.now(timezone.utc) - timestamp(latest["created_time"])
    if not timedelta(0) <= age < timedelta(hours=24):
        raise ValueError("The incoming message is outside the 24-hour reply window")

    result = request(account + "/messages", {"recipient": {"id": recipient}, "message": {"text": text}})
    try:
        sent = opaque(result.get("message_id"))
        if sent == inbound or result.get("recipient_id") != recipient:
            raise ValueError
    except ValueError:
        raise ValueError("Reply unconfirmed. Check Direct before retrying.") from None
    return dict(accepted=True, recipient=recipient, message_id=sent)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="command", required=True)
    for name in ("inbox", "messages", "reply"):
        parser = sub.add_parser(name, allow_abbrev=False)
        parser.add_argument("account", help="Instagram professional account ID")
        if name != "inbox":
            parser.add_argument("conversation")
        if name == "reply":
            parser.add_argument("inbound", help="Latest incoming message ID. Supply reply text on stdin.")
            parser.add_argument("recipient", help="Sender's Instagram-scoped contact ID")
            parser.add_argument("--confirm-recipient", help="Repeat the recipient ID for a live reply")
            parser.add_argument("--confirm-reply", help="Digest from the approved offline preview")
        else:
            parser.add_argument("--limit", type=int, default=5)
            parser.add_argument("--fetch", action="store_true", help="Read online")
            if name == "messages":
                parser.add_argument("--show-private", action="store_true", help="Include names and text")
    args = cli.parse_args(argv)
    try:
        if args.command == "reply":
            raw = sys.stdin.buffer.read(1001)
            result = reply(args.account, args.conversation, args.inbound, args.recipient,
                           raw.decode("utf-8"), args.confirm_recipient, args.confirm_reply)
        else:
            result = listing(args.account, getattr(args, "conversation", None), args.limit,
                             args.fetch, getattr(args, "show_private", False))
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except UnicodeError:
        cli.error("Use UTF-8 reply text up to 1000 bytes and a UTF-8 terminal")
    except ValueError as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
