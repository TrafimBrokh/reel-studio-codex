# Editable vector layers

In the [local editor](studio.md), open **Инструменты → Графика → Векторный слой**. Start with a rectangle, ellipse, star, arrow or line. For a free path choose **Свой контур**. Click with **Перо** to add corners or drag to create Bézier handles. Drag existing points or the selected point’s handles. **Сгладить** converts a corner, **+ Точка** subdivides the next segment, and **Замкнуть** enables a fill. Click the fill and stroke buttons to toggle each paint.

Apply to add a layer at the playhead. Select that layer and reopen the same tool to edit it. Deselect it to draw a separate layer. Use the timeline inspector for transforms, opacity, keyframes and timing. Cmd/Ctrl+Z undoes changes in the open dialog or reverses the applied edit after it closes. Save the project to keep changes.

## Command line

Start with a v2 project and choose fresh output names. This example adds a curved, open stroke.

```sh
S="$SKILL_DIR/scripts"
cat > curve.json <<'JSON'
{"closed":false,"stroke":"#80ebc6","width":12,
 "points":[[64,384,64,384,64,128],[448,384,448,128,448,384]]}
JSON
python3 -B "$S/tool_vectors.py" project.json curve.json --at 1 --duration 2 --out "new edit/project.json"
```

Use the printed clip ID with `--clip ID` and the resulting project as input to revise that layer in another project copy. The existing clip keeps its timing and transforms. New layers use the next track and the project frame grid.

Each image clip stores one path in `vector`. Coordinates use a 512 × 512 square. A point is `[x,y]` or `[x,y,inX,inY,outX,outY]` with absolute handles. Use 2–128 points, at least 3 when closed. Paints are `fill` and `stroke` in `#RRGGBB` or null. Open paths require a stroke. Stroke width ranges from 0.25 to 96 units. Edges clip at the square boundary.

Each application bakes a fresh transparent PNG for normal playback and export. Keep the referenced PNGs including the editor’s hidden `.reel-studio` directory for saved versions. The cache uses at least 1024 pixels per side, up to 4096, accounting for the current peak scale. Reapply after a large zoom to refresh it. Extreme enlargement can soften edges. Geometry is static between edits. Compound paths, gradients and SVG import are unsupported.
