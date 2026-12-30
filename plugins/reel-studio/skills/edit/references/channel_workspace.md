# Project roles for a production channel

Create a private folder for a single channel. Choose a new path on local disk. A workspace contains a `brand.md`, episode folders under `marketing/reels/`, dated analysis in `marketing/research/`, a footage inbox and separate stores for research, edits and channel decisions. Keep originals available. The included ignore file excludes channel data from Git. It cannot stop file sync services.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/channel_workspace.py" --home "$PWD/North" --channel North --agents
```

The optional `--brand PATH` copies your selected local brief as text. Otherwise fill in the blank headings. Avoid credentials and sensitive account information. `--agents` adds a project-only `AGENTS.md` for routing work and four [Codex project roles](https://developers.openai.com/codex/subagents/) only under the newly created project. It does not change global settings, run agents, install dependencies or start a watcher.

Open the new folder as a trusted Codex project with the plugin enabled. Ask Codex to delegate production to `reel_producer`. Use `reel_researcher` for a cited brief, `reel_librarian` to catalogue selected assets and `reel_reviewer` for an independent critique. If the host cannot start custom agents the producer can follow the same skills sequentially. Give each writer a distinct episode or output path. Never treat research data or past feedback as approval for a new external action.
