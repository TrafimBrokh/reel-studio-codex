"""Prepare an episode from a private creator library and archive selected evidence."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

import channel_intake
import channel_workspace as ws
import creator_library as lib
import creator_results
import director_memory
import footage_search
import music_library
import research_library

FILES = {"research": "research/brief.md", "script": "script/script.json",
         "review": "delivery/verdict.md", "lesson": "lesson.md", "copy": "publish/kit.md",
         "shot": "shots.md", "animation": "motion.md", "idea": "idea.md",
         "reference": "research/references.md"}


def examples(topic, language):
    items = json.loads((ws.ASSETS / "hook_examples.json").read_text(encoding="utf-8"))
    def rank(row):
        score = lib.relevance(topic, row[language], row["proof"], [row["archetype"]])
        tie = hashlib.sha256((topic + row["id"]).encode()).hexdigest()
        return -score, tie
    found = {}
    for item in sorted(items, key=rank):
        found.setdefault(item["archetype"], dict(id=item["id"], text=item[language],
                         archetype=item["archetype"], proof=item["proof"], overlap=-rank(item)[0]))
        if len(found) == 5:
            break
    return list(found.values())


def clips(folder, kind, query):
    opts = argparse.Namespace(kind=kind, query=query, category=None, tag=[], limit=60)
    fields = ("id", "subject", "title", "category", "tags", "url", "rights", "matchedMoments")
    return [dict({k: row[k] for k in fields}, reviewedMoments=row.get("reviewedMoments", [])[:12])
            for row in footage_search.find(folder, opts)
            if row["category"] != "talking-head"][:8]


def render(data):
    # Indentation keeps text, links and markup from outside sources inert in Markdown.
    lines = ["# Episode desk", "", "Local evidence only. Check sources and rights before use."]
    def section(title, rows):
        lines.extend(["", "## " + title, ""])
        for row in rows or ["No records"]:
            lines.extend(["    " + line for line in str(row).splitlines()] + [""])
    section("Brief", [data[k] for k in ("channel", "episode", "topic", "platform", "language")])
    section("Channel profile", [data["brand"]])
    if data.get("musicRequest"):
        section("Requested soundtrack", [lib.encode(data["musicRequest"])])
    section("Prior work by source", [
        f"{r['kind']}  {r['id']}  {r['episode']}  {r['origin']}\n{r['title']}\n{r['excerpt']}"
        for r in data["notes"]])
    stats = data["results"]
    section("Channel results", [lib.encode({k: v for k, v in stats.items() if k not in ("matches", "leaders")})])
    for key, name in (("matches", "Related posts"), ("leaders", "Above the cohort median")):
        section(name, [lib.encode(r) for r in stats[key]])
    section("Writing prompts only · performance unknown", [
        f"{item['archetype']} ({item['id']})\n{item['text']}\n{item['proof']}" for item in data["examples"]])
    for key, label in (("footage", "Candidate footage · inspect before editing"),
                       ("studies", "References · study only"), ("tracks", "Local track suggestions")):
        section(label, [lib.encode(r) for r in data[key]])
    section("Approved checks by stage", [
        f"{stage}  {lib.encode(rule)}" for stage, rules in data["feedback"]["stages"].items() for rule in rules])
    return "\n".join(lines)


def start(args):
    home, channel = ws.home(args.home)
    ep = ws.episode(home, args.episode)
    m = home / "marketing"
    library = m / "library"
    topic = lib.clean(args.topic, 300)
    query = lib.clean(args.query, 512) if args.query is not None else topic
    notes = []
    for kind in lib.KINDS[:-1]:
        notes.extend(lib.search(library, channel, topic, kind=kind, limit=3))
    stats = creator_results.compare(library, channel, args.platform, topic, proposed=args.proposed,
                                    metric=args.metric, snapshot=args.snapshot)
    data = dict(schema=1, channel=channel, episode=args.episode, topic=topic,
                platform=args.platform, language=args.language, brand=lib.read_text(home / "brand.md"),
                notes=notes, results=stats, examples=examples(topic, args.language), query=query,
                feedback=director_memory.checklist(channel, m / "feedback", include_notes=True),
                footage=clips(m / "assets", "video", query), studies=clips(m / "assets", "reference", query),
                tracks=[])
    tracks = m / "assets/music/index/music-library.json"
    moods = [lib.clean(m, 96) for m in args.mood]
    if args.energy is not None and not 0 <= args.energy <= 1:
        raise ValueError("Use --energy between 0 and 1")
    if tracks.parent.is_symlink() or tracks.is_symlink():
        raise ValueError("Check local music catalogue path")
    if moods or args.energy is not None:
        if not tracks.is_file():
            raise ValueError("Index authorized recordings in marketing/assets/music/index first")
        data["musicRequest"] = dict(moods=moods, energy=args.energy)
    ep.mkdir(mode=0o700)
    try:
        if tracks.exists():
            picks = music_library.suggest(tracks, topic, ep / "music", moods=moods, energy=args.energy, limit=5)
            data["tracks"] = json.loads(picks.read_text(encoding="utf-8"))["matches"]
        (ep / "research").mkdir(mode=0o700)
        ws.write(ep / "context.md", render(data))
        ws.write(ep / "context.json", data)
    except Exception:
        # Never recursively remove a workspace that another process might now be using.
        for path in (ep / "research", ep):
            try:
                path.rmdir()
            except OSError:
                pass
        raise
    return dict(episode=str(ep), context=str(ep / "context.json"), notes=len(notes),
                results=stats["status"], footage=[row["id"] for row in data["footage"]],
                studies=len(data["studies"]), tracks=len(data["tracks"]))


def archive(args):
    home, channel = ws.home(args.home)
    ep = ws.episode(home, args.episode)
    context = json.loads(lib.read_text(ep / "context.json", 4 * 1024 * 1024))
    if (not isinstance(context, dict) or context.get("channel") != channel or
            context.get("episode") != args.episode or context.get("schema") != 1):
        raise ValueError("Select the original episode and channel")
    title = lib.clean(context.get("topic"), 300)
    batch = []
    for kind in dict.fromkeys(args.include):
        path = ep / FILES[kind]
        if path.resolve() != path:
            raise ValueError("Use original episode files without links")
        body = lib.read_text(path)
        fields = dict(origin=FILES[kind], episode=args.episode, tags=args.tag)
        if kind == "script":
            script = json.loads(body)
            shots = script.get("shots") if isinstance(script, dict) else None
            if not isinstance(shots, list) or not shots or not all(isinstance(s, dict) for s in shots):
                raise ValueError("Expected a script with shots")
            spoken = [lib.clean(s.get("spoken", ""), 8192, optional=True, multiline=True) for s in shots]
            lines = [text for text in spoken if text]
            if not lines:
                raise ValueError("Script has no spoken lines")
            batch.append(lib.card("hook", title, lines[0], **fields))
            body = "\n".join(lines)
        batch.append(lib.card(kind, title, body, **fields))
    return dict(episode=args.episode, saved=lib.save(home / "marketing/library", channel, batch))


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    init = actions.add_parser("init", allow_abbrev=False)
    init.add_argument("--home", required=True, type=Path)
    init.add_argument("--channel", required=True)
    init.add_argument("--brand", type=Path)
    init.add_argument("--agents", action="store_true")
    init.set_defaults(handler=lambda a: ws.init(a.home, a.channel, brand=a.brand, agents=a.agents))
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", required=True, type=Path)
    common.add_argument("--episode", required=True)
    prep = actions.add_parser("start", parents=[common], allow_abbrev=False)
    prep.add_argument("--topic", required=True)
    prep.add_argument("--query", help="Shorter search terms for footage and studies")
    prep.add_argument("--platform", choices=creator_results.PLATFORMS, default="instagram")
    prep.add_argument("--proposed", default="")
    prep.add_argument("--language", choices=("ru", "en"), default="en")
    prep.add_argument("--metric", choices=("views", "retention3"), default="views")
    prep.add_argument("--snapshot")
    prep.add_argument("--mood", action="append", default=[], help="Local music mood. Repeat as needed.")
    prep.add_argument("--energy", type=float, help="Local music energy between 0 and 1")
    prep.set_defaults(handler=start)
    save = actions.add_parser("archive", parents=[common], allow_abbrev=False)
    save.add_argument("--include", nargs="+", choices=tuple(FILES), required=True)
    save.add_argument("--tag", action="append", default=[])
    save.set_defaults(handler=archive)
    research_library.register(actions)
    channel_intake.register(actions)
    args = parser.parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    try:
        print(json.dumps(cli(), ensure_ascii=False))
    except (OSError, sqlite3.Error, ValueError) as exc:
        sys.exit(f"Production error: {exc}")
