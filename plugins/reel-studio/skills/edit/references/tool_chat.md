# Chat edit proposals

Start Studio in the usual way. Exact commands work offline with no model.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/studio.py" "my edit/project.json" --open
```

Try `what is selected?`, `масштаб 120%`, `zoom in by 20%`, `громкость 40%`, `mute`, `speed 1.5x`, `разрежь здесь`, `ч/б`, `title Hello`, `маркер Старт` or `seek 00:02.5`. Give one command at a time. Percentages for scale and volume set an absolute value. Relative commands like `тише` and `zoom in` default to a 20% change from the clip setting. `text Hello` replaces selected text. `title Hello` proposes a new text clip.

## Timeline and library

Expand the clip list in chat to check multiple clips, or use `select 1,3`. These numbers refer to the current project array, starting at **1**. Track numbers also start at 1. Selection changes in chat stay in that dialog. Check the numbers again after a split or deletion.

| English | Russian | Result |
| --- | --- | --- |
| `timeline` | `таймлайн` | List clips with times and tracks |
| `select track 2` | `выбери дорожку 2` | Select a track's entire group |
| `select all` | `выбери все` | Select all clips |
| `shift by -0.5s` | `сдвинь на -0,5с` | Shift the selection by half a second |
| `move 1,3 to 5s` | `перемести 1,3 на 5с` | Start the group at 5 seconds and preserve relative timing |
| `move 1,3 to track 2` | `перемести 1,3 на дорожку 2` | Place both clips on track 2 |
| `trim from 1 to 3` | `обрежь с 1 до 3` | Keep seconds 1–3 of each selected clip, leaving gaps |
| `reorder 3,1,2` | `порядок 3,1,2` | Rearrange adjacent, non-overlapping clips on one track, keeping gaps between slots |
| `swap tracks 1 and 2` | `поменяй дорожки 1 и 2` | Exchange two tracks and their mixer settings |
| `find coffee` | `найди кофе` | Search labels, actions, OCR, descriptions, speech, titles and markers |
| `find speech hello` | `найди в речи привет` | Search captions and indexed speech |
| `add scene 2 at 3s` | `добавь сцену 2 на 3с` | Add a full indexed scene on a new upper track |
| `add asset 1 on track 2` | `добавь файл 1 на дорожку 2` | Insert a registered asset at the cursor |

To load a prepared speech and visual index, run

```sh
S="$SKILL_DIR/scripts"
python3 "$S/studio.py" "my edit/project.json" --index "my edit/scene index" --open
```

Search returns up to 50 results. A scene shows source times and up to 12 intersecting timeline placements as `#clip @ seconds`. Speech search prefers exact timed phrases when a word index is available and otherwise matches terms within scenes. A matched phrase can span more than one scene. Check the boundaries before inserting footage. Chat does not transcribe unindexed audio.

With a time range, each selected clip must overlap it. Property edits and deletion affect those intersections. A split needs the playhead inside every target. Clear the range before trimming, moving or reordering whole clips. Relative settings are calculated per clip. A locked target or an invalid operation blocks the batch. Moving or adding clips allows overlap. Only direct commands like `delete clip` can propose deletion. Review the proposal and click **Применить** to validate and apply it in one undo step. Saving remains separate.

## Optional local vision

For open questions, start a trusted local Ollama server with [cloud disabled](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features) and use the exact name of an already installed [vision model](https://docs.ollama.com/capabilities/vision). For example, with a locally installed `gemma3:4b` run

```sh
S="$SKILL_DIR/scripts"
REEL_CHAT_MODEL=gemma3:4b python3 "$S/studio.py" "my edit/project.json" --open
```

The planner checks model details on `127.0.0.1:11434` and rejects cloud names and reported remote aliases. It sends the request, up to six recent history entries, playback and selection details, the clip and asset catalogue, markers, mixer settings, titles, indexed scene descriptions, recognised text, available speech and word timings, and one optional JPEG preview to [Ollama chat](https://docs.ollama.com/api/chat). A still frame cannot show motion or convey sound. The tool does not install models, follow redirects or contact a fallback provider. If the model or its reply is unusable, try the offline commands above.

The planner uses numeric references in place of media paths. User text and captions may contain sensitive details. Requests exceeding 256,000 characters of JSON context are rejected. The effective model window can be smaller. Structured replies support up to 64 actions, including group edits. The editor resolves references against the original snapshot, checks locks and rejects stale replies.
