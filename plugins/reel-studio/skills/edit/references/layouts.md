# Split screen, picture in picture and collages

In the [editor](studio.md), import local images or videos. Choose **Монтаж → Разделённый экран и коллажи**. Pick a layout, a source for each numbered cell and optional video offsets in seconds. The thumbnail preview shows the beginning of each file. Adjust the common start and duration before adding the clips. Select an existing cell and reopen the same tool to replace its source. Undo applies to the whole operation.

For a new two-panel scene, use a blank [v2 project](timeline.md) and media stored beside it. All input media arguments are relative to the input JSON directory or absolute. Output JSON paths are rebased automatically.

```sh
S="$SKILL_DIR/scripts"
python3 -B "$S/project.py" --fps 25 -o scene.json
python3 -B "$S/tool_layouts.py" add scene.json horizontal "wide shot.mp4" detail.png \
  --at 0 --duration 2 --offsets 1 0 --audio 1 -o split.json
python3 -B "$S/tool_layouts.py" replace split.json layout-1-2 "detail 2.mp4" \
  --offset 0.5 -o updated.json
python3 -B "$S/timeline.py" check updated.json
```

- `horizontal` stacks top and bottom, `vertical` places left and right, `grid` fills a 2 × 2 grid in reading order, and `triptych` stacks three rows.
- `feature-left` and `feature-top` put a large first panel next to two smaller cells. `pip-tl`, `pip-tr`, `pip-bl` and `pip-br` place the second source over the first in the specified corner.
- New cells use separate available tracks above overlapping pictures. Existing sound continues. All new cells start muted unless you select one with `--audio` using one-based numbering. Video must cover the interval from its offset. Images take a zero offset.
- Each cell uses a centered crop. Extreme aspect ratios that would require over 5× scale get a tighter crop. Replace recalculates the crop, mask and scale, preserving timing, track, position and effects. Use the clip ID in the editable project JSON. Keep that file for replacement, since a normalized render copy may omit layout metadata. Reapply the layout after changing canvas aspect ratio.
