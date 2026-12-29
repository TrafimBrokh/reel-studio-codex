# Chat edit proposals

Start Studio in the usual way. Exact commands work offline with no model.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/studio.py" "my edit/project.json" --open
```

Try `what is selected?`, `масштаб 120%`, `zoom in by 20%`, `громкость 40%`, `mute`, `speed 1.5x`, `разрежь здесь`, `ч/б`, `title Hello`, `маркер Старт` or `seek 00:02.5`. Give one command at a time. Percentages for scale and volume set an absolute value. Relative commands like `тише` and `zoom in` default to a 20% change from the clip setting. `text Hello` replaces selected text. `title Hello` proposes a new text clip.

Clip operations require a selection. With a time range, the target is its intersection with the selected clip. Place the playhead inside that span for a split. The planner returns a message and up to eight proposed actions. Review them before applying. It cannot change a project or read media files itself. Only a direct command such as `delete clip` can propose deletion.

## Optional local vision

For open questions, start a trusted local Ollama server with [cloud disabled](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) and use the exact name of an already installed [vision model](https://docs.ollama.com/capabilities/vision). For example, with a locally installed `gemma3:4b` run

```sh
S="$SKILL_DIR/scripts"
REEL_CHAT_MODEL=gemma3:4b python3 "$S/studio.py" "my edit/project.json" --open
```

The planner checks model details on `127.0.0.1:11434` and rejects cloud names and reported remote aliases. It sends the request, up to six recent history entries, playback and selection details including selected text, and one optional JPEG preview to [Ollama chat](https://docs.ollama.com/api/chat). A still frame cannot show motion or convey sound. The tool does not install models, follow redirects or contact a fallback provider. If the model or its reply is unusable, try the offline commands above.
