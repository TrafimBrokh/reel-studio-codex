"""Local account profiles for the editor and approved Reel Studio commands."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

ROOT = Path.home() / ".local/share/reel-studio/accounts"
HERE = Path(__file__).resolve().parent
KEYCHAIN = "reel-studio.accounts"
USER, DIRECT, PAGE = "REEL_IG_USER_TOKEN", "REEL_IG_DIRECT_TOKEN", "REEL_IG_PAGE_TOKEN"
YT, TT, BUSINESS = "YOUTUBE_ACCESS_TOKEN", "REEL_TIKTOK_TOKEN", "REEL_TIKTOK_BUSINESS_TOKEN"

# Each entry fixes the token destination, script and subcommand. Replies use the
# editor review flow exclusively. File arguments are only accepted by the CLI.
ROUTES = {
    "instagram": {
        "comments": (USER, "ig_comments", "list"),
        "replies": (USER, "ig_comments", "replies"),
        "reply": (USER, None),
        "hide": (USER, "ig_comments", "hide"),
        "show": (USER, "ig_comments", "show"),
        "inbox": (DIRECT, "ig_direct", "inbox", "{account}"),
        "messages": (DIRECT, "ig_direct", "messages", "{account}"),
        "direct_reply": (DIRECT, None),
        "insights": (USER, "ig_insights"),
        "status": (PAGE, "instagram", "--status"),
        "publish": (PAGE, "instagram", "--account", "{account}"),
    },
    "youtube": {
        "comments": (YT, "youtube_comments", "list"),
        "reply": (YT, None),
        "moderate": (YT, "youtube_comments", "moderate"),
        "insights": (YT, "youtube_stats"),
        "publish": (YT, "youtube_publish"),
    },
    "tiktok": {
        "comments": (BUSINESS, "tiktok_comments", "list", "{account}"),
        "reply": (BUSINESS, None),
        "insights": (TT, "tiktok_stats"),
        "profile": (TT, "tiktok", "profile"),
        "draft": (TT, "tiktok", "draft"),
        "status": (TT, "tiktok", "status"),
        "publish": (TT, "tiktok_publish"),
    },
    **{service: {op: (key, script, op) for op in ("list", "import", "upload")}
       for service, key, script in [("drive", "REEL_GOOGLE_DRIVE_TOKEN", "gdrive"),
                                    ("dropbox", "REEL_DROPBOX_TOKEN", "dropbox_media")]},
}
if (HERE / "account_ideas.py").is_file():
    ROUTES["instagram"]["ideas"] = (USER, "account_ideas")


def profile(service, name, source, allow, account=""):
    if not isinstance(service, str) or service not in ROUTES:
        raise ValueError("Выберите сервис")
    if not isinstance(name, str) or not re.fullmatch("[A-Z][A-Z0-9_]{0,23}", name):
        raise ValueError("Имя профиля — до 24 символов A–Z, 0–9 и _, первый символ — буква")
    if source not in ("env", "keychain"):
        raise ValueError("Выберите переменные окружения или Связку ключей")
    if not isinstance(allow, list) or not all(isinstance(a, str) and a in ROUTES[service] for a in allow):
        raise ValueError("Неизвестное разрешение")
    pattern = {"instagram": r"[1-9][0-9]{0,31}", "tiktok": r"[a-zA-Z0-9._~+/-]{1,256}={0,2}"}
    if service == "tiktok" and not set(allow).intersection({"reply", "comments"}):
        pattern["tiktok"] = "(?:" + pattern["tiktok"] + ")?"
    if not isinstance(account, str) or not re.fullmatch(pattern.get(service, ""), account):
        raise ValueError("Укажите ID профессионального аккаунта Instagram или TikTok open_id")
    return dict(service=service, name=name, source=source, account=account, allow=sorted(set(allow)))


def _read(path):
    if path.is_symlink():
        raise ValueError("Недопустимый путь к профилям")
    if not path.exists():
        return dict(profiles=[], active={}, revision="")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        profiles = [profile(**row) for row in state["profiles"]]
        keys = {(p["service"], p["name"]) for p in profiles}
        if (len(profiles) != len(keys) or not re.fullmatch("[a-f0-9]{32}", state["revision"])
                or not set(state["active"].items()) <= keys):
            raise ValueError
        return dict(profiles=profiles, active=state["active"], revision=state["revision"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ValueError("Не удалось прочитать профили аккаунтов") from None


def registry(action="list", *, service=None, name=None, record=None, revision=None):
    """Update under a cross-process lock. Never put secrets in this file."""
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if ROOT.is_symlink():
        raise ValueError("Недопустимый каталог профилей")
    path = ROOT / "profiles.json"
    with os.fdopen(os.open(ROOT / "lock", os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = _read(path)
        if revision is not None and revision != state["revision"]:
            raise ValueError("Профили изменились. Откройте панель заново")
        if action == "list":
            return state
        if action == "save":
            record = profile(**record)
            service, name = record["service"], record["name"]
        rows = state["profiles"]
        existing = next((p for p in rows if p["service"] == service and p["name"] == name), None)
        if action != "save" and not existing:
            raise ValueError("Профиль не найден")
        if action in ("save", "remove") and existing:
            rows.remove(existing)
        if action == "save":
            rows.append(record)
        if action in ("save", "use"):
            state["active"][service] = name
        elif action == "remove":
            if state["active"].get(service) == name:
                del state["active"][service]
        else:
            raise ValueError("Неизвестное действие")
        state["revision"] = secrets.token_hex(16)
        with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False, encoding="utf-8") as file:
            json.dump(state, file, indent=2)
        os.replace(file.name, path)
        return state


def selected(service, name, revision=None):
    state = registry(revision=revision)
    if not isinstance(service, str) or not name or state["active"].get(service) != name:
        raise ValueError("Сначала выберите активный профиль")
    return next(p for p in state["profiles"] if p["service"] == service and p["name"] == name)


def route(p, op):
    if not isinstance(op, str) or op not in p["allow"]:
        raise ValueError("Действие запрещено для выбранного профиля")
    return ROUTES[p["service"]][op]


def slot(p, key):
    return key if p["name"] == "DEFAULT" else key + "_" + p["name"]


def child_env(p, op):
    """Resolve just one fixed slot and pass it only to an isolated child."""
    key = route(p, op)[0]
    name = slot(p, key)
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    env.update(PYTHONNOUSERSITE="1", PYTHONUTF8="1")
    if p["source"] == "env":
        value = os.environ.get(name, "")
    else:
        try:
            raw = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN,
                                  "-a", name, "-w"], capture_output=True, check=True, env=env,
                                 timeout=45).stdout
            value = raw.decode("ascii").rstrip("\r\n")
        except (OSError, UnicodeError, subprocess.SubprocessError):
            raise ValueError(f"Недоступен ключ {KEYCHAIN} / {name}") from None
    if not re.fullmatch(r"[!-~]{1,8192}", value):
        raise ValueError(f"Нет подходящего ключа {name}")
    env[key] = value
    if p["service"] == "instagram":
        env["REEL_META_VERSION"] = os.environ.get("REEL_META_VERSION", "")
        env["REEL_IG_ACCOUNT_ID"] = p["account"]
        if op == "publish":
            env["REEL_IG_VIDEO_URL"] = os.environ.get("REEL_IG_VIDEO_URL", "")
    return env


def run(p, op, args):
    _, script, *prefix = route(p, op)
    if not script:
        raise ValueError("Для отправки ответа откройте «Аккаунты» в редакторе")
    if p["service"] == "instagram" and any(a.split("=")[0] == "--account" for a in args):
        raise ValueError("ID берётся из профиля")
    command = [sys.executable, "-B", str(HERE / (script + ".py"))]
    command.extend(arg.format(account=p["account"]) for arg in prefix)
    return subprocess.run(command + args, env=child_env(p, op)).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list")
    for action in ("save", "use", "remove", "run"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        cmd.add_argument("service", choices=ROUTES)
        cmd.add_argument("name")
        if action == "save":
            cmd.add_argument("--source", choices=("env", "keychain"), default="env")
            cmd.add_argument("--account", default="")
            cmd.add_argument("--allow", nargs="+", default=[])
        if action == "run":
            cmd.add_argument("op")
            cmd.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.action == "run":
            return run(selected(args.service, args.name), args.op, args.args)
        if args.action == "list":
            state = registry()
        elif args.action == "save":
            state = registry("save", record=profile(args.service, args.name, args.source,
                                                    args.allow, args.account))
        else:
            state = registry(args.action, service=args.service, name=args.name)
        print(json.dumps(state, indent=2))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
