"""Portable checks. Read only repository sources, without importing plugin code."""
import ast
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "plugins/reel-studio"
SKILL = PLUGIN / "skills/edit"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_manifest():
    catalog = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
    plugin = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    matches = [p for p in catalog["plugins"] if p["name"] == "reel-studio"]
    require(len(matches) == 1 and plugin["name"] == "reel-studio", "Plugin identity mismatch")
    source = matches[0]["source"]
    require(source["source"] == "local" and (ROOT / source["path"]).resolve() == PLUGIN,
            "Marketplace source must point to the local plugin")
    require(re.fullmatch(r"\d+\.\d+\.\d+", plugin["version"]), "Expected a numeric plugin version")
    interface = plugin["extensions"]["com.openai"]["interface"]
    for field in ("displayName", "shortDescription", "longDescription"):
        require(isinstance(interface[field], str) and interface[field].strip(), f"Missing {field}")
    prompts = interface["defaultPrompt"]
    require(isinstance(prompts, list) and prompts and all(isinstance(s, str) and s.strip() for s in prompts),
            "Expected non-empty default prompts")
    skills = ("edit", "producer", "competitors", "screenplay", "sourcing", "motion-graphics", "opening",
              "film-review", "editor-memory", "covers", "publish-kit", "library", "fetch-image", "fetch-media")
    for name in skills:
        skill = (PLUGIN / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
        header = re.match(r"^---\n(.+?)\n---\n", skill, re.S)
        require(header and re.search(rf"^name: +{name} *$", header[1], re.M)
                and re.search(r"^description: +\S", header[1], re.M), f"Invalid {name} skill header")
    for entry in ("studio", "producer", "hyperframes", "gemini_review", "producer_frames", "film_review",
                  "competitors", "screenplay", "scenes", "opening_review", "director_memory",
                  "covers", "publish_kit", "review_script", "production", "creator_results", "creator_library",
                  "channel_workspace", "channel_intake", "research_library", "fetch-media", "fetch-image",
                  "media_library", "build_book", "review_loop", "short_captions", "music_library", "story_mix",
                  "recut_plan", "simulator_capture", "cover_select", "talking_check", "hook_examples",
                  "take_voice", "adaptive_opening", "music_feel", "line_motion", "gemini_format", "verify_recut"):
        require((SKILL / "scripts" / f"{entry}.py").is_file(), f"Missing {entry} entry point")
    agents = SKILL / "assets/agents"
    for role in ("reel_producer", "reel_researcher", "reel_librarian", "reel_reviewer"):
        path = agents / (role + ".toml")
        require(path.is_file(), f"Missing role {role}")
        try:
            import tomllib
        except ModuleNotFoundError:
            continue  # Python 3.9/3.10. Parse on the Python 3.12 CI job.
        definition = tomllib.loads(path.read_text(encoding="utf-8"))
        require(definition.get("name") == role, f"Unexpected role name for {path.name}")
        require(all(isinstance(definition.get(k), str) and definition[k].strip()
                    for k in ("description", "developer_instructions")), f"Check instructions in {path.name}")
    require((agents / "workspace.md").is_file(), "Missing project instructions")
    print("Validated Reel Studio", plugin["version"], "with", len(skills), "skills")


def check_links():
    count = guides = 0
    docs = [ROOT / "README.md", ROOT / "README.ru.md", *sorted((PLUGIN / "skills").glob("*/SKILL.md")),
            *sorted((SKILL / "references").glob("*.md")), *sorted((ROOT / "docs").glob("*.md"))]
    for document in docs:
        body = document.read_text(encoding="utf-8")
        for raw in re.findall(r"\]\(([^ )\n]+)\)", body):
            link = urlsplit(raw)
            if link.scheme or link.netloc or not link.path:
                continue
            path = (document.parent / unquote(link.path)).resolve()
            require(ROOT in path.parents and path.exists(), f"{document.relative_to(ROOT)} links to missing {raw}")
            count += 1
            if document == SKILL / "SKILL.md" and path.parent == SKILL / "references":
                guides += 1
    require(guides > 0, "The skill has no local guide links")
    print(f"Checked {count} local Markdown links, including {guides} skill references")


def check_sources():
    total = 0
    for folder in (".agents", "demo", "mobile", "plugins", "site", "tests"):
        for path in sorted((ROOT / folder).rglob("*")):
            if "node_modules" in path.parts or not path.is_file():
                continue
            if path.suffix == ".py":
                source = path.read_bytes()
                ast.parse(source, str(path), feature_version=9)
                compile(source, str(path), "exec")
            elif path.suffix in {".js", ".cjs", ".mjs"}:
                subprocess.run(["node", "--check", str(path)], check=True)
            elif path.suffix in {".json", ".webmanifest"}:
                json.loads(path.read_text(encoding="utf-8"))
            elif path.suffix == ".sh":
                subprocess.run(["sh", "-n", str(path)], check=True)
            else:
                continue
            total += 1
    for name in ("Reel-Studio.command", "Connect-Gemini.command"):
        launcher = ROOT / name
        require(launcher.stat().st_mode & 0o111, f"{name} must be executable")
        subprocess.run(["sh", "-n", str(launcher)], check=True)
    print(f"Checked {total} source files and both macOS launchers")


if __name__ == "__main__":
    check_manifest()
    check_links()
    check_sources()
