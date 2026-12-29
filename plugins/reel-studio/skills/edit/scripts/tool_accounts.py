"""Editor account manager and single-use review for public and Direct replies."""
import argparse
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time

import accounts

REPLY = {"reply", "direct_reply"}
FIELDS = {
    "instagram": {"comments": ["media"], "reply": ["media", "comment", "text"], "inbox": [],
                  "messages": ["conversation"], "direct_reply": ["conversation", "inbound", "recipient", "text"]},
    "youtube": {"comments": ["video"], "reply": ["comment", "text"]},
    "tiktok": {"comments": ["video"], "reply": ["video", "comment", "text"]},
    "drive": {"list": ["folder"]},
    "dropbox": {"list": ["folder"]},
}


def catalog():
    return {service: dict(slots={op: route[0] for op, route in routes.items()},
                          fields=FIELDS[service]) for service, routes in accounts.ROUTES.items()}


def reply(provider, account, op, fields, send=False):
    """Reuse the original adapters, including their live target checks."""
    text = fields["text"]
    if op == "direct_reply":
        import ig_direct
        params = (account, fields["conversation"], fields["inbound"], fields["recipient"], text)
        plan = ig_direct.reply(*params)
        if send:
            return ig_direct.reply(*params, fields["recipient"], plan["confirmation"])["message_id"]
    elif provider == "instagram":
        import ig_comments
        comment = fields["comment"]
        result = ig_comments.action("reply", fields["media"], comment, text, comment if send else None)
        if send:
            return result["reply_id"]
    elif provider == "youtube":
        import youtube_comments
        args = argparse.Namespace(action="reply", comment=fields["comment"], text=text, send=send)
        result = youtube_comments.comments(args)
        if send:
            return result["replyId"]
    elif provider == "tiktok":
        import tiktok_comments
        args = argparse.Namespace(action="reply", comment=fields["comment"], video=fields["video"],
                                  account=account, text=text, confirm_reply=None)
        plan = tiktok_comments.comments(args)
        if send:
            args.confirm_reply = plan["confirmation"]
            return tiktok_comments.comments(args)["replyId"]
    else:
        raise ValueError("Недоступный сервис")


def read(provider, account, op, fields):
    """Show one page of untrusted data. Only verified field names can fill IDs."""
    if op == "comments":
        if provider == "instagram":
            import ig_comments
            rows = ig_comments.listing(fields["media"])["comments"]
            keys = ("username", "id")
        elif provider == "youtube":
            import youtube_comments
            args = argparse.Namespace(video=fields["video"], limit=20, page=None,
                                      fetch=True, status="published")
            rows = youtube_comments.threads(args)["comments"]
            keys = ("author", "commentId")
        else:
            import tiktok_comments
            args = argparse.Namespace(action="list", video=fields["video"], account=account,
                                      limit=20, cursor=0, fetch=True)
            rows = tiktok_comments.comments(args)["comments"]
            keys = ("display_name", "comment_id")
        return [dict(label=f"{r.get(keys[0]) or ''} · {r[keys[1]]}", text=r.get("text", ""),
                     fill=dict(comment=str(r[keys[1]]))) for r in rows if not r.get("parent_comment_id")]
    if op in ("inbox", "messages"):
        import ig_direct
        result = ig_direct.listing(account, fields.get("conversation"), fetch=True, private=op == "messages")
        if op == "inbox":
            return [dict(label=row["updated_time"], text=row["conversation"],
                         fill=dict(conversation=row["conversation"])) for row in result["conversations"]]
        return [dict(label=f"{row.get('username') or row['contact_id']} · {row['created_time']}",
                     text=row.get("text", ""), fill=dict(inbound=row["message_id"], recipient=row["contact_id"])
                     if i == 0 and row["direction"] == "incoming" else {})
                for i, row in enumerate(result["messages"])]
    if provider == "drive":
        import gdrive
        rows = gdrive.list_page(fields["folder"] or "root", None)["files"]
        return [dict(label=row["name"], text=row["id"]) for row in rows]
    if provider == "dropbox":
        import dropbox_media
        rows = dropbox_media.list_page(fields["folder"] or "/", None)["entries"]
        return [dict(label=row["name"], text=row["path_display"]) for row in rows]
    raise ValueError("Недоступная операция")


def online(profile, op, fields):
    # The server is threaded. Never install another profile's token in os.environ.
    # Stdin also keeps private messages out of process arguments.
    env = accounts.child_env(profile, op)
    key = accounts.route(profile, op)[0]
    payload = json.dumps([profile["service"], profile["account"], op, fields]).encode()
    failed = "Сервис не подтвердил операцию. Проверьте доступ и состояние в сервисе перед повтором."
    mode = "--confirmed-reply" if op in REPLY else "--read-only"
    try:
        job = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), mode], env=env,
                             input=payload, capture_output=True, timeout=200, check=True)
        if env[key].encode() in job.stdout:
            raise ValueError
        return json.loads(job.stdout)
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ValueError(failed) from None


def handle(session, data):
    action = data.get("action")
    if action == "list":
        return dict(accounts.registry(), catalog=catalog(), keychain=accounts.KEYCHAIN)
    name, service = data.get("name"), data.get("service")
    revision = data.get("revision")
    if not isinstance(revision, str):
        raise ValueError("Обновите список профилей")
    if action in ("save", "use", "remove"):
        session.account_review = None
        record = None
        if action == "save":
            record = accounts.profile(service, name, data.get("source"), data.get("allow"),
                                      data.get("account", ""))
        return accounts.registry(action, service=service, name=name, record=record, revision=revision)

    # studio serializes tool requests with the per-session lock. Consume even
    # failed confirmations, so timeouts or double clicks never replay a send.
    pending = getattr(session, "account_review", None)
    session.account_review = None
    profile = accounts.selected(service, name, revision)
    if action == "check":
        slots = {}
        for allowed in profile["allow"]:
            name = accounts.slot(profile, accounts.route(profile, allowed)[0])
            if name in slots:
                continue
            try:
                accounts.child_env(profile, allowed)
                slots[name] = True
            except ValueError:
                slots[name] = False
        return dict(available=slots)
    op, fields = data.get("op"), data.get("fields")
    accounts.route(profile, op)
    expected = FIELDS[service].get(op)
    if (expected is None or not isinstance(fields, dict) or set(fields) != set(expected)
            or not all(isinstance(v, str) and len(v) <= 5000 and "\x00" not in v
                       and (k == "folder" or v.strip()) for k, v in fields.items())):
        raise ValueError("Проверьте поля и длину ответа")
    if action == "read" and op not in REPLY:
        return online(profile, op, fields)
    if action not in ("preview", "send") or op not in REPLY:
        raise ValueError("Недоступная операция")
    signed = json.dumps([revision, profile, op, fields], sort_keys=True).encode()
    digest = hashlib.sha256(signed).digest()
    if action == "preview":
        try:
            reply(service, profile["account"], op, fields)
        except ValueError:
            raise ValueError("Проверьте ID и длину текста. Для Direct допустимо до 1000 байт UTF-8.") from None
        nonce = secrets.token_urlsafe(24)
        session.account_review = (nonce, digest, time.monotonic() + 300)
        return dict(review=nonce, profile=profile, fields=fields, op=op)
    if (not pending or data.get("confirm") is not True or pending[0] != data.get("review")
            or pending[1] != digest or pending[2] <= time.monotonic()):
        raise ValueError("Сначала проверьте актуальный текст и получателя")
    return online(profile, op, fields)


if __name__ == "__main__":
    # This subprocess has no command or file selector. Never relay an exception,
    # raw service response or child stderr to the editor.
    if sys.argv[1:] not in (["--confirmed-reply"], ["--read-only"]):
        sys.exit("Use accounts.py or the Accounts panel in Reel Studio")
    provider, account_id, operation, values = json.load(sys.stdin)
    if (operation in REPLY) != (sys.argv[1] == "--confirmed-reply"):
        sys.exit("Invalid operation")
    if operation in REPLY:
        output = dict(accepted=reply(provider, account_id, operation, values, send=True))
    else:
        output = dict(rows=read(provider, account_id, operation, values))
    print(json.dumps(output))
