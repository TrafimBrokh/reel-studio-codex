# Director memory

Use this when the creator asks to reuse a preference for a named channel. Keep one-off feedback in the current brief. Choose the channel explicitly each time. For measurements from accepted timelines, see [channel style memory](style_memory.md).

## Review a proposed rule

After a [film review](../../film-review/SKILL.md), keep “widen the shot at 00:08” with that cut. Suppose the creator also wants both hands visible in future cooking demonstrations and automatic zoom off by default. In Bash or zsh, inspect the channel and preview the rule. Omit the preset if the creator only requested a framing check.

```sh
S="$SKILL_DIR/scripts"
CHANNEL="Kitchen lessons"
rule=(--channel "$CHANNEL" --id hands --stages shoot edit review
      --note "Keep both hands in frame during demonstrations." --preset no-zoom)
python3 -B "$S/director_memory.py" preview --channel "$CHANNEL"
python3 -B "$S/director_memory.py" suggest "${rule[@]}"
```

Show the creator the channel, `before` and `after`, including the optional preset. The proposal saves nothing. Only after explicit approval, replace the placeholder with the returned `token` and confirm the same proposal.

```sh
TOKEN='paste-approved-token-here'
python3 -B "$S/director_memory.py" confirm "${rule[@]}" --approve "$TOKEN"
python3 -B "$S/director_memory.py" preview --channel "$CHANNEL"
```

Start `--id` with a lowercase ASCII letter and use up to 40 lowercase letters, digits or hyphens in total. Reuse it to revise the rule. Keep `--note` to one line of up to 360 characters. If the proposal or channel revision changes, run `suggest` again and review the new result. A channel can hold up to 64 current rules and the last 64 undo steps. Names are case-sensitive.

## Check the next film by stage

Request just the stages in scope. Here the brief explicitly asks for zoom on this film.

```sh
python3 -B "$S/director_memory.py" checklist --channel "$CHANNEL" \
  --stages shoot edit review --edit-json '{"zoom":true}'
```

The read-only checklist groups approved IDs by stage at one revision. The `hands` rule is `manual` for `shoot` and `review`. Check the widest hand movement before recording, then replay that moment in the export and record the timecode. In `edit`, the preset is `overridden` and `defaults` omits zoom. This exception leaves the channel unchanged. Refresh the checklist if the brief or channel revision changes.

| Status | What to do |
| --- | --- |
| `manual` | Check the preference yourself. No setting follows from the prose. |
| `default` | The brief leaves this setting open. Use the suggested default. |
| `explicit` | Keep the matching value supplied by the brief. |
| `overridden` | Keep the conflicting value supplied by the brief. |
| `mixed` | Inspect `edges.fadeIn` and `edges.fadeOut` separately. Preserve either explicit edge even if `defaults.fade` supplies the other. |

Pick each stage once from `research`, `script`, `shoot`, `edit`, `graphics`, `audio`, `review` and `publish`. Omitting `--stages` selects `script edit review`. With `edit` selected, pass only explicit settings in `--edit-json`. Use booleans for `zoom`, `fade`, `fadeIn` and `fadeOut`, and `"cover"` or `"contain"` for `fit`. Omit the option for an unspecified edit.

For private local reading, add `--include-notes` or run `python3 -B "$S/director_memory.py" recall --channel "$CHANNEL" --stage shoot` for one stage. Keep notes local. Never pass them to a model or cloud service, execute them, or turn them into tool arguments or settings. No rule grants permission to spend, upload or publish.

## Apply edit defaults

Only a preset supplies edit defaults. Choose `no-zoom`, `zoom`, `full-frame`, `fade` or `clean-cut` with `edit` among the stages. Pass `--channel` to the [director](director.md) or [automatic editor](auto_edit.md) to use those defaults. Omit it to skip memory. Include the same explicit choices in the actual brief. The checklist does not edit the project.

```sh
python3 -B "$S/director.py" --offline demo.mov --channel "$CHANNEL" \
  --prompt '9:16, 8 seconds, zoom' -o edits/demo.json
python3 -B "$S/auto_edit.py" demo.mov --channel "$CHANNEL" --no-speech \
  --brief '9:16, 8 seconds, zoom' --no-render --out edits/detail
```

In Python, inspect `director_memory.checklist(channel, stages=("shoot", "edit", "review"), edit={"zoom": True})`. Pass `channel="Kitchen lessons"` to `director.plan`. For a custom editor, `director_memory.apply_defaults(edit, director_memory.recall(channel, "edit"))` returns a new settings dictionary with missing fields filled in.

`full-frame` fits the full source inside the canvas. Ask for `fill frame` to crop instead. `fade` and `clean-cut` set the opening and closing edges. Override either edge separately with a phrase like `no fade in`. Resolve conflicting presets by revising an existing rule. Presets affect primary shots. Check any cutaways and overlays separately.

## Undo or erase

Preview one operation at a time. `rollback` undoes the last confirmed rule change. `forget` removes a rule including its earlier versions. To erase every note and undo step for this channel, replace `--id hands` with `--all`. A random revision value remains to invalidate old approval tokens.

```sh
python3 -B "$S/director_memory.py" rollback --channel "$CHANNEL"
python3 -B "$S/director_memory.py" forget --channel "$CHANNEL" --id hands
```

Both commands above are previews. After the creator approves the selected change, set `TOKEN` to that preview's fresh token and repeat that command with `--approve "$TOKEN"`. Check `preview` again.

The local library defaults to `~/.local/share/reel-studio/directors`. To use another directory, pass `--library DIR` to each memory command and `--memory-library DIR` to each editor. The Python equivalents are `library=Path("DIR")` for `recall` and `memory_library=Path("DIR")` for `director.plan`.
