"""Create a dedicated, local production workspace with optional project agents."""
import argparse
import json
import os
from pathlib import Path
import re
import sys

from creator_library import clean, read_text

ASSETS = Path(__file__).resolve().parents[1] / "assets"
MARKER = ".reel-channel.json"
FOLDERS = ("library", "reels", "scripts", "research/_runs", "assets/_inbox", "assets/b-roll",
           "assets/graphics", "assets/brand-assets", "assets/reference-clips", "assets/music",
           "animations", "covers", "calendar", "feedback", "drop")
AGENTS = ("reel_producer", "reel_researcher", "reel_librarian", "reel_reviewer")


def write(path, data):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as f:
        f.write(text.rstrip() + "\n")


def home(root):
    root = Path(root).expanduser().absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Select an existing production workspace")
    root = root.resolve()
    data = json.loads(read_text(root / MARKER, 4096))
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("Unknown channel format")
    for child in ("marketing", *("marketing/" + f for f in FOLDERS)):
        p = root / child
        if p.resolve() != p or not p.is_dir():
            raise ValueError("Restore the original production folder structure before use")
    return root, clean(data.get("channel"))


def episode(root, slug):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", slug):
        raise ValueError("Choose a short lower-case episode ID without path components")
    path = root / "marketing/reels" / slug
    if path.is_symlink():
        raise ValueError("Choose a real episode folder")
    return path


def init(root, channel, *, brand=None, agents=False):
    """Use a fresh destination. Never install a global role or edit a user's current config."""
    root = Path(root).expanduser().absolute()
    channel = clean(channel)
    notes = read_text(brand) if brand else (
        f"# {channel}\n\n## Audience and promise\n\n## Voice and phrases to avoid\n\n"
        "## On-camera or faceless format\n\n## Content series and current goal\n\n"
        "## Approved facts and sources\n\n## Palette, font and cover reference\n\n"
        "## Reusable media and rights\n\n## Publishing conditions\n\nDrafts only.\n")
    templates = {role: read_text(ASSETS / "agents" / (role + ".toml")) for role in AGENTS} if agents else {}
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    root = root.resolve()
    m = root / "marketing"
    m.mkdir(mode=0o700)
    for folder in FOLDERS:
        (m / folder).mkdir(parents=True, mode=0o700)
    write(root / ".gitignore", "/marketing/\n/brand.md\n/.reel-channel.json\n.env*\n.DS_Store")
    write(root / "brand.md", notes)
    write(m / "research/competitor-list.md", "# One public handle per line for explicitly requested research")
    write(m / "assets/README.md", """# Local asset inventory

Drop only selected originals into `../drop/`. Index them with the fetch-media skill.
`_inbox/` contains indexed video copies, stills and sidecars. Search by category, tags and shot evidence.
`reference-clips/` is study only. Keep the creator's own marks under `brand-assets/`,
cleared illustrations under `graphics/` and locally authorised tracks under `music/`.
Store approved channel preferences in `../feedback/` and short source-backed notes in `../library/`.
""")
    if templates:
        write(root / "AGENTS.md", read_text(ASSETS / "agents/workspace.md"))
        agent_dir = root / ".codex/agents"
        agent_dir.mkdir(mode=0o700, parents=True)
        for role, text in templates.items():
            write(agent_dir / (role + ".toml"), text)
    write(root / MARKER, dict(schema=1, channel=channel))
    return dict(home=str(root), channel=channel, agents=list(templates), brand=str(root/"brand.md"))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--home", required=True, type=Path)
    parser.add_argument("--channel", required=True)
    parser.add_argument("--brand", type=Path)
    parser.add_argument("--agents", action="store_true", help="Install project-only Codex role definitions")
    args = parser.parse_args()
    print(json.dumps(init(args.home, args.channel, brand=args.brand, agents=args.agents), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(f"Workspace error: {exc}")
