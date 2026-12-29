# Animated keyword emphasis

Use timed words and a v2 project as in [karaoke](karaoke.md). This option is off by default.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/karaoke.py" project.json words.json --emphasis --out auto-words
python3 -B "$S/karaoke.py" project.json words.json --keyword launch --keyword '50%' \
  --emphasis-color '#FFD05C' --emphasis-size 1.25 --out selected-words
python3 -B "$S/timeline.py" render selected-words/project.json --out export-words
```

- `--emphasis` ranks numbers, acronyms, repeated topics, word length and speech duration. It skips common English and Russian fillers. This local heuristic can miss the intended meaning. Review `emphasis.json` for selections and display times in seconds.
- Ask Codex to read the transcript and pass each important word via `--keyword` for editorial control. It matches all occurrences, ignoring case and surrounding sentence punctuation. With both options, explicit choices win and other phrases use auto selection. Only single tokens are accepted. Words sharing a start frame animate together.
- Accented words reserve extra space, take a distinct colour when spoken and briefly grow in place. `--emphasis-size` accepts 1.05 to 1.6 times the normal size. `--no-pop` keeps size and colour without animation. Single-frame words cannot animate.
- Settings round-trip through `style.json`. The output contains up to two extra transparent PNG clips per accent. The SRT retains plain phrase text.
