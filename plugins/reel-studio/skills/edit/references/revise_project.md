# Revise existing versions together

Choose 1–20 trusted v2 project files with different filenames. Each project keeps its own cuts, frame rate and layout. The command stages all edits before creating the new folder. It writes editable JSON, with paths relative to that folder. Keep the original media available.

```sh
S="$SKILL_DIR/scripts"
python3 "$S/revise_project.py" "variants/01.json" "variants/03.json" \
  --instruction 'append media; заголовок «Летняя серия»; match reference' \
  --media "end card.png" --reference "color sample.mov" --out "new versions"
python3 "$S/revise_project.py" "new versions/01.json" \
  --instruction 'замени клип 1; trim to 2s; CTA "Try it"' \
  --media "new opening.mp4" --out "second review"
```

Instructions use a local grammar, up to 2,000 characters and 16 commands. Separate commands with a semicolon or newline. Order matters. Unsupported commands, missing text matches and unused inputs fail the batch.

| Examples | Result |
| --- | --- |
| `title "Sale"` · `замени заголовок на «Распродажа»` · `финал «Узнать больше»` | Update the opening or closing text in place, or add a layer for up to 2.5 seconds if missing. |
| `replace "old" with "new"` · `замени «А» на «Б»` | Replace literal, case-sensitive text in all editable text layers. |
| `remove captions` · `убери субтитры` | Remove text clips marked as captions. |
| `trim to 4.5s` · `сократи до 4,5 сек` | Keep the beginning through the chosen frame, adjusting markers and animation. |
| `mute` · `выключи звук` · `громкость 40%` · `volume 40%` | Set all video and audio clip volumes and their volume keys. Track gain still applies. |
| `append media` · `добавь видео` | Append all new pictures on track 0. Stills last three seconds. Mix supplied audio files in sequence on track 1 from zero at 25%, ending by the last frame. |
| `replace clip 2` · `замени клип 2` | Replace the second non-blurred picture ordered by time then track. Use one image or a video long enough at the existing speed. |
| `warm` · `сделай теплее` · `cool` · `mono` · `vivid` · `effect none` | Change the effect on all pictures except blurred layers. |
| `match reference` · `цвет как в референсе` | Pick an effect per source using mean warmth and saturation from one middle frame per reference. If a midpoint seek yields no frame, use the first frame. Blur stays intact. Reference timing and audio stay out of the edit. |

For [alternate edits](variations.md), `title` and `CTA` prefer the base layers. `hook` and `outro` prefer the top numbered opening and ending overlays. Either command works when only one layer exists. A recut may split a title into several pieces. Revisions update numbered fragments starting at `-2` that still share the same track and original text.

Use up to 200 repeated `--media` inputs and five distinct `--reference` images or videos separate from timeline media. Supply one command to consume each group. Review track visibility and mixing before export. Image-based captions and baked-in words cannot be edited as text.

For local integration, call `revise_many(projects, selected, instruction, media=paths, references=refs, allowed_sources=allowed)`. Supply a mapping of version IDs to projects and a list of selected IDs. The returned mapping contains only new copies for selected IDs. Use canonical absolute paths and build the allowlist from trusted originals and selected uploads before processing client instructions. The CLI trusts the local project files you pass it.
